import sys,json,hashlib,tempfile,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_local as b
from supervoid_engine_dev.platform import verify_build,COMPOSE,Refused
from supervoid_engine_dev.runtime_bundle import package_bundle,open_bundle
H=lambda data:hashlib.sha256(data).hexdigest()
with tempfile.TemporaryDirectory() as d:
 root=Path(d)/'build';ctx=root/'context';ctx.mkdir(parents=True)
 back=b.copy(b.ROOT/'supervoid-backend',ctx/'backend',b.BACK)
 platform=b.copy(b.ROOT/'supervoid-platform',ctx,b.PLATFORM)
 template=b.ROOT/'packages/supervoid-dev/src/supervoid_engine_dev/compose.yaml'
 (ctx/'compose.yaml').write_bytes(template.read_bytes())
 platform['compose.yaml']=H(template.read_bytes())
 assets={'index.html':H(b'fixture')}
 (ctx/'dist').mkdir();(ctx/'dist/index.html').write_bytes(b'fixture')
 (ctx/'assets.json').write_text(json.dumps(assets))
 wheels={}
 for n in ['supervoid_engine-1.0.0-py3-none-any.whl','supervoid_engine_ske-0.1.1-py3-none-any.whl','supervoid_engine_adv_001-0.1.1-py3-none-any.whl','supervoid_engine_offline-0.1.4-py3-none-any.whl']:
  p=ctx/'wheelhouse'/n;p.parent.mkdir(exist_ok=True);shutil.copyfile(b.ROOT/'release/wheelhouse'/n,p);wheels['wheelhouse/'+n]=H(p.read_bytes())
 (ctx/'offline-requirements.txt').write_bytes(b'fixture');wheels['offline-requirements.txt']=H(b'fixture')
 receipt={'build_profile':b.profile.PROFILE_ID,'backend_tests':b.profile.BACKEND_TEST_COUNT,
          'frontend_test_files':list(b.TESTS),'frontend_tests':b.profile.FRONTEND_TEST_COUNT,
          'backend_sources':len(back),'host_gate_mode':'loopback-instance-v1','execution_authorized':False,
          'frontend':b.tree(b.ROOT/'supervoid-frontend',b.FRONT),
          'backend':back,'platform':platform,'assets':assets,'wheels':wheels}
 (root/'build-receipt.json').write_text(json.dumps(receipt))
 assert set(back)==set(b.profile.BACKEND_FILES)
 verify_build(root)
 archive=Path(d)/'runtime.zip';pin=package_bundle(root,archive)
 with open_bundle(archive,pin) as extracted: verify_build(extracted)
 receipt['frontend_tests']=53;(root/'build-receipt.json').write_text(json.dumps(receipt))
 try: verify_build(root)
 except Refused: pass
 else: raise AssertionError('stale receipt accepted')
 print('SYNTHETIC RECEIPT ROUNDTRIP AND STALE REJECTION: PASS')
