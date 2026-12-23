import unittest
from supervoid_engine_runtime_offline import Refused
from supervoid_engine_runtime_offline.records import _schema,inspect_records
from supervoid_engine_runtime_offline.semantic import path_key
from test_records import specimen,seal

class SemanticTests(unittest.TestCase):
    def test_path_refusal(self):
        for path in ('../x','a/../x','C:/x','a\\b','a//b','a/NUL.txt','a/x.','a/x ','/x','a/x:stream'):
            with self.subTest(path=path),self.assertRaises(Refused): path_key(path)
    def test_path_case_alias(self):
        self.assertEqual(path_key('A/B'),path_key('a/b'))
    def test_invalid_authority_interval(self):
        r=specimen(_schema()['$defs']['authority_snapshot'],_schema()['$defs'])
        with self.assertRaisesRegex(Refused,'AUTHORITY_INTERVAL'): inspect_records([seal(r)])
    def test_missing_artifact_roles(self):
        d=_schema()['$defs']; r=specimen(d['runtime_manifest'],d); b=r['binding']; b['source']=f"binding:{b['id']}:{b['revision']}:{b['digest']}"; b['compatibility_alias']='binding:'+b['digest']
        with self.assertRaisesRegex(Refused,'ARTIFACT_ROLE'): inspect_records([seal(r)])
    def test_physical_volume_mismatch(self):
        d=_schema()['$defs']; r=specimen(d['physical_resource_manifest'],d); r['volume_id']='different'
        with self.assertRaisesRegex(Refused,'PHYSICAL_VOLUME'): inspect_records([seal(r)])
