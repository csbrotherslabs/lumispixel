"""Static routing guard regressions, independent of app database."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.verify_iw18_continuity_contract import DJANGO, ROOT, Route, audit


class ContinuityRoutingTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.write(DJANGO,"run: python manage.py test apps.x.explicit")
        self.write("apps/x/test_domain.py","def test_domain(): pass")
        self.write("apps/x/explicit.py","class A:\n    def test_explicit(self): pass")
        self.write("apps/x/local.py","def test_local(): pass")
        self.routes=(Route("scope","apps/x/test_domain.py","discovery"),
                     Route("scope","apps/x/explicit.py","ci_explicit","apps.x.explicit"),
                     Route("supplemental","apps/x/local.py","explicit_local"))

    def write(self,path,value):
        dest=self.root/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(value,encoding="utf-8")

    def test_exact_classification(self):
        counts,errors=audit(self.root,self.routes)
        self.assertEqual(counts,{"ci_explicit":1,"discovery":1,"explicit_local":1})
        self.assertEqual(errors,[])

    def test_missing_ci_reference_fails(self):
        self.write(DJANGO,"unrelated")
        self.assertTrue(any("Missing explicit CI reference" in e for e in audit(self.root,self.routes)[1]))

    def test_missing_or_non_test_source_fails(self):
        (self.root/"apps/x/test_domain.py").unlink()
        self.write("apps/x/local.py","def helper(): pass")
        errors=audit(self.root,self.routes)[1]
        self.assertTrue(any("Missing or invalid acceptance module" in e for e in errors))
        self.assertTrue(any("No local test definition" in e for e in errors))

    def test_duplicate_or_wrong_mode_fails(self):
        errors=audit(self.root,self.routes+(self.routes[0],Route("scope","apps/x/local.py","discovery")))[1]
        self.assertTrue(any("Duplicate route" in e for e in errors))
        self.assertTrue(any("Discovery route not named" in e for e in errors))

    def test_repository_routes_remain_resolvable(self):
        counts,errors=audit(ROOT)
        self.assertEqual(errors,[])
        self.assertGreater(counts["ci_explicit"],0)
        self.assertGreater(counts["discovery"],0)
        self.assertGreater(counts["explicit_local"],0)
