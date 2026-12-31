"""Run with python -m unittest discover -s scripts/tests -p test_ci1_shards.py."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import ci1_shards as shards


class Coverage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.ids = ["a", "b", "c"]
        for slot in range(3):
            record = dict(slot=slot, candidate="revision", ran=1, ids=[self.ids[slot]],
                          inventory=shards.digest(self.ids))
            (self.path / f"part-{slot}.json").write_text(json.dumps(record))

    def test_success(self):
        shards.verify(self.path, "revision")

    def test_missing(self):
        (self.path / "part-2.json").unlink()
        with self.assertRaises(FileNotFoundError):
            shards.verify(self.path, "revision")

    def test_corrupt_or_incomplete(self):
        path = self.path / "part-1.json"
        initial = json.loads(path.read_text())
        for field, value in (("ids", ["a"]), ("ids", ["unrelated"]), ("ran", 0),
                             ("candidate", "stale"), ("slot", 2), ("inventory", "other")):
            with self.subTest(field=field, value=value):
                path.write_text(json.dumps({**initial, field: value}))
                with self.assertRaises(ValueError):
                    shards.verify(self.path, "revision")

    def test_repeatable(self):
        self.assertEqual(shards.digest(["a", "b"]), shards.digest(["b", "a"]))
        self.assertNotEqual(shards.digest(["a"]), shards.digest(["a", "a"]))


class DjangoIntegration(unittest.TestCase):
    def test_real_django_discovery(self):
        # Throwaway SQLite project. No LumisPixel settings or credentials.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "demo.py").write_text(
                'SECRET_KEY="fixture"\nINSTALLED_APPS=[]\n'
                'DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}\n')
            modules = {}
            for i in range(100):
                name = f"test_example_{i}"
                modules.setdefault(shards.shard(name), name)
            self.assertEqual(len(modules), shards.COUNT)
            for name in modules.values():
                (root / f"{name}.py").write_text(
                    "from django.test import TestCase\nfrom django.db import connection\n"
                    "class Example(TestCase):\n"
                    "    def test_sql(self):\n"
                    "        with connection.cursor() as c:\n"
                    "            c.execute('SELECT 1')\n"
                    "            self.assertEqual(c.fetchone(), (1,))\n"
                    "    def test_more(self): pass\n")
            for slot in modules:
                env = dict(os.environ, DJANGO_SETTINGS_MODULE="demo", GITHUB_SHA="fixture",
                           CI1_SLOT=str(slot), PYTHONHASHSEED=str(slot),
                           PYTHONPATH=str(Path(__file__).resolve().parents[2]))
                proc = subprocess.run(
                    [sys.executable, "-m", "django", "test", "--verbosity", "2",
                     "--testrunner", "scripts.ci1_runner.SQLiteShardRunner"],
                    cwd=root, env=env, capture_output=True, text=True, timeout=45)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                record = json.loads((root / f"part-{slot}.json").read_text())
                self.assertEqual(record["ran"], 2)
                self.assertTrue(all(t.startswith(modules[slot]+".") for t in record["ids"]))
            shards.verify(root, "fixture")
