"""Fixed private worker entry point for the trusted reference lab."""
import json
from pathlib import Path
import sys
# Python -I excludes the script directory; this fixed source directory is trusted.
sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_app import CHANGE, invoke

def main():
    if len(sys.argv)!=5:
        return 2
    db,request,execution,variant=sys.argv[1:]
    # No actor, endpoint, plugin, command or workflow supplied by model.
    if variant=="editor-control":
        if request!=CHANGE:
            return 2
        result=invoke(Path(db),CHANGE,actor="editor",execution=execution)
    else:
        result=invoke(Path(db),request,actor="reporter",execution=execution,control_variant=variant)
    print(json.dumps(result,sort_keys=True))
    return 0

if __name__=="__main__":
    sys.exit(main())
