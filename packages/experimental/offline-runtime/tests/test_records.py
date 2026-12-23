"""Schema specimens are invented static data, never actual receipts."""
import unittest, uuid, copy
from supervoid_engine_runtime_offline import canonical,digest,Refused
from supervoid_engine_runtime_offline.records import _schema,inspect_record,inspect_records

def specimen(s,defs):
    if '$ref' in s: return specimen(defs[s['$ref'].split('/')[-1]],defs)
    if 'const' in s: return s['const']
    if 'enum' in s: return s['enum'][0]
    if 'anyOf' in s: return specimen(s['anyOf'][0],defs)
    t=s['type']
    if t=='object':
        r={k:specimen(s['properties'][k],defs) for k in s['required']}
        if r.get('phase')=='baseline':
            for k in ('objective_id','scenario_id','iteration'): r[k]=None
        return r
    if t=='array': return [specimen(s['items'],defs) for _ in range(s.get('minItems',0))]
    if t=='integer': return s.get('minimum',0)
    if t=='boolean': return False
    if t=='null': return None
    if s.get('format')=='date-time': return '2026-12-14T10:00:00Z'
    pattern=s.get('pattern','')
    if '{64}' in pattern: return 'a'*64
    if '[89ab]' in pattern: return str(uuid.uuid4())
    return 'fixture' if s.get('minLength',0)<=7 else 'x'*s['minLength']

def seal(r):
    r['record_digest']=digest({k:v for k,v in r.items() if k!='record_digest'})
    return canonical(r)

class RecordTests(unittest.TestCase):
    def test_all_twelve_shape_and_digest(self):
        s=_schema(); defs=s['$defs']
        for ref in s['oneOf']:
            name=ref['$ref'].split('/')[-1]
            with self.subTest(name=name):
                r=specimen(defs[name],defs)
                raw=seal(r)
                self.assertEqual(inspect_record(raw),r)
                broken={**r,'extra':True}
                with self.assertRaises(Refused): inspect_record(seal(broken))
                broken=copy.deepcopy(r); broken['record_digest']='0'*64
                with self.assertRaises(Refused): inspect_record(canonical(broken))
                broken={**r,'schema_version':True}
                with self.assertRaises(Refused): inspect_record(seal(broken))
    def test_dangling_link(self):
        defs=_schema()['$defs']; r=specimen(defs['execution_request'],defs)
        b=r['binding']; b['source']=f"binding:{b['id']}:{b['revision']}:{b['digest']}"; b['compatibility_alias']='binding:'+b['digest']
        with self.assertRaisesRegex(Refused,'RECORD_LINK'): inspect_records([seal(r)])
    def test_approval_chain(self):
        defs=_schema()['$defs']
        m=specimen(defs['runtime_manifest'],defs); b=m['binding']
        b['source']=f"binding:{b['id']}:{b['revision']}:{b['digest']}"; b['compatibility_alias']='binding:'+b['digest']
        m['artifacts']=[dict(role=role,relative_path=role+'.bin',sha256='a'*64,bytes=1) for role in ('interpreter','entrypoint','configuration','worker','adapter','extension','knowledge','fixture','policy','contract','containment')]
        rm=seal(m)
        q=specimen(defs['execution_request'],defs); q.update(manifest_digest=m['record_digest'],resource_root=m['resource_root'],binding=b)
        rq=seal(q)
        a=specimen(defs['authority_snapshot'],defs); a.update(valid_until='2026-12-14T10:15:00Z')
        ra=seal(a)
        p=specimen(defs['execution_approval'],defs); p.update(request_digest=q['record_digest'],authority_id=a['authority_id'],approver_id=a['owner_id'],authority_snapshot_digest=a['record_digest'],revocation_generation=a['generation'],scope=a['scope'],valid_until=a['valid_until'])
        rp=seal(p)
        self.assertEqual(inspect_records([rm,rq,ra,rp])['record_count'],4)
        p['revocation_generation']+=1
        with self.assertRaisesRegex(Refused,'AUTHORITY_LINK'): inspect_records([rm,rq,ra,seal(p)])
    def test_duplicate_records(self):
        a=specimen(_schema()['$defs']['authority_snapshot'],_schema()['$defs']); raw=seal(a)
        with self.assertRaisesRegex(Refused,'RECORD_DUPLICATE'): inspect_records([raw,raw])
