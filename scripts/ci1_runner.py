"""Opt-in runner for the full SQLite regression job only."""
import json
import os
from pathlib import Path

from django.conf import settings
from django.test.runner import DiscoverRunner
from django.test.utils import iter_test_cases

from scripts.ci1_shards import COUNT, digest, shard


class SQLiteShardRunner(DiscoverRunner):
    def build_suite(self, *args, **kwargs):
        if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
            raise RuntimeError("CI1 sharding requires SQLite")
        slot = int(os.environ["CI1_SLOT"])
        if slot not in range(COUNT) or self.parallel > 1:
            raise ValueError("Invalid shard or nested parallelism")
        tests = list(iter_test_cases(super().build_suite(*args, **kwargs)))
        chosen = [t for t in tests if shard(type(t).__module__) == slot]
        if not chosen:
            raise RuntimeError("Empty SQLite shard")
        self.record = dict(slot=slot, candidate=os.environ["GITHUB_SHA"],
                           inventory=digest(t.id() for t in tests),
                           ids=[t.id() for t in chosen])
        print(f"SQLite shard {slot}: {len(chosen)} of {len(tests)} discovered tests")
        return self.test_suite(chosen)

    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        if result.wasSuccessful():
            self.record["ran"] = result.testsRun
            path = Path(f"part-{self.record['slot']}.json")
            path.write_text(json.dumps(self.record))
        return result
