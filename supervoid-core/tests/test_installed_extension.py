"""Entry-point discovery test, only when the separate fixture wheel is installed."""
import unittest
from importlib.util import find_spec
from supervoid_engine import Registry
@unittest.skipUnless(find_spec("atlas_fixture_extension"),"Separate fixture wheel not installed")
class InstalledExtension(unittest.TestCase):
    def test_entry_point(self):
        registry=Registry(discover=True)
        obj,=registry.knowledge.resolve("FIXTURE.INSTALLED")
        self.assertEqual(registry.owner(obj).unit_id,"installed-fixture")
        self.assertEqual(obj.id,"installed.objective")
