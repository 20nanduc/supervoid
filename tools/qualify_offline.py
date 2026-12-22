"""Run recovered offline fixture regressions without historical archive paths."""
from pathlib import Path
import os,sys,unittest
root=Path(__file__).resolve().parent.parent/"packages/experimental"
for name in ("offline-sdk","offline-review","offline-runtime","offline-evidence"):
    sys.path.insert(0,str(root/name/"src"))
sys.path.insert(0,str(root/"execution-bridge/execution_bridge/src"))
os.environ["ATLAS_LOCAL_EXAMPLES"]=str(root/"offline-evidence/examples")
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(root/"offline-sdk/tests")))
if not (r.wasSuccessful() and r.testsRun==22 and not r.skipped):raise SystemExit(2)
print("22 OFFLINE FIXTURE TESTS PASS; NO NATIVE EXECUTION OR UPLOAD")
