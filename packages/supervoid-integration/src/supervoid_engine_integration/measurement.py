"""Measure staged files and pinned installed distributions without importing them."""
import hashlib
import csv
import io
import base64
import json
import os
import re
import stat
import sys
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath
from importlib import metadata, util
from zipfile import ZipFile

PINS = {
    "supervoid-engine": ("1.0.0", "supervoid_engine", "1e7c2da0410a0482f70119ce2c7fd01e9e1cd6866c60a8584abe2c0ceebd8e2a"),
    "supervoid-engine-ske": ("0.1.1", "supervoid_engine_ske", "7ed8debbecacb80db98ddb6c6fd790126489b2f233e953dd2146509a093a2350"),
    "supervoid-engine-adv-001": ("0.1.1", "supervoid_engine_adv_001", "b79b8b605b4604e62fe21c8110efabd933a6f4007e1de62bf8a4355147e55d8f"),
}
HF02_HASH = "85e2c13eb36dd245f3c88df8caebe3ee7596264bed0eb86a814ff014bc7e932e"
class PlanningError(ValueError):
    """Fixed reason only; never echoes user-supplied contents."""
def require(ok, code):
    if not ok:
        raise PlanningError(code)
def sha(data):
    return hashlib.sha256(data).hexdigest()
def canon(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",",":"),allow_nan=False).encode("utf-8")
def norm_name(value):
    return re.sub(r"[-_.]+","-",value).lower()
def safe_path(s):
    require(type(s) is str and len(s)<=240 and all(re.fullmatch(r"[A-Za-z0-9_.-]+", q) and q not in (".","..") and not q.endswith(".") and not PureWindowsPath(q).is_reserved() for q in s.split("/")) and PurePosixPath(s).as_posix()==s and not s.startswith("/"),"INVALID_PATH")
    return s
def no_link(p):
    st=p.lstat()
    require(not stat.S_ISLNK(st.st_mode) and not (getattr(st,"st_file_attributes",0)&0x400),"LINK_OR_REPARSE")
    return st
def safe_root(path):
    p=Path(os.path.abspath(path))
    for ancestor in reversed([p,*p.parents]):
        no_link(ancestor)
    require(p.is_dir(),"ROOT_NOT_DIRECTORY")
    return p
# Windows path stat and handle stat can disagree on the deprecated ctime
# field even with identical file contents (P05A-DEF-001).
_WINDOWS = sys.platform == "win32"

def _bounded(s, limit):
    require(stat.S_ISREG(s.st_mode) and 0 <= s.st_size <= limit
            and s.st_nlink == 1, "NOT_BOUNDED_REGULAR_FILE")
    require(not (getattr(s,"st_file_attributes",0)&0x400), "LINK_OR_REPARSE")
    require(s.st_ino != 0, "FILE_IDENTITY_UNAVAILABLE")
    return s

def _identity(s):
    common=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_mode,s.st_nlink)
    if _WINDOWS:
        birth=getattr(s,"st_birthtime_ns",None)
        require(type(birth) is int, "FILE_IDENTITY_UNAVAILABLE")
        return common+(birth,getattr(s,"st_file_attributes",0))
    return common+(s.st_ctime_ns,)

def _handle_identity(s):
    # Compare ctime only within the same observation API on Windows.
    return _identity(s)+(s.st_ctime_ns,) if _WINDOWS else _identity(s)

def read_regular(path,limit=16*1024*1024):
    before=_bounded(no_link(path),limit)
    expected=_identity(before)
    with path.open("rb") as f:
        opened=_bounded(os.fstat(f.fileno()),limit)
        require(_identity(opened)==expected,"FILE_CHANGED")
        data=f.read(limit+1)
        after=_bounded(os.fstat(f.fileno()),limit)
        require(len(data)==before.st_size and _identity(after)==expected
                and _handle_identity(opened)==_handle_identity(after),"FILE_CHANGED")
        require(_identity(_bounded(no_link(path),limit))==expected,"FILE_CHANGED")
        # Resolve the pathname independently while the first handle remains
        # open, and confirm identity and same-API change-time consistency.
        with path.open("rb") as reopened:
            again=_bounded(os.fstat(reopened.fileno()),limit)
            tail=_bounded(os.fstat(f.fileno()),limit)
            require(_handle_identity(opened)==_handle_identity(again)
                    ==_handle_identity(tail),"FILE_CHANGED")
        require(_identity(_bounded(no_link(path),limit))==expected,"FILE_CHANGED")
    return data
def measure_tree(root):
    """Explicit staged root only; no imports, no recursive customer environment capture."""
    root=safe_root(root)
    result=[]
    count=0
    total=0
    pending=[root]
    while pending:
        directory=pending.pop()
        no_link(directory)
        for p in sorted(directory.iterdir()):
            count+=1
            require(count<=1024,"TREE_LIMIT")
            name=safe_path(p.relative_to(root).as_posix())
            require(len(name.split("/"))<=12,"TREE_LIMIT")
            st=no_link(p)
            if stat.S_ISDIR(st.st_mode):
                pending.append(p)
            else:
                data=read_regular(p)
                total+=len(data)
                require(total<=64*1024*1024,"TREE_LIMIT")
                result.append({"path":name,"sha256":sha(data),"bytes":len(data)})
    require(len({x["path"].casefold() for x in result})==len(result),"AMBIGUOUS_PATH")
    return sorted(result,key=lambda x:x["path"])
def measure_environment():
    # Only the digest is returned. pip freeze may include internal file URLs.
    p=subprocess.run([sys.executable,"-I","-m","pip","freeze","--all"],capture_output=True,check=True,timeout=30)
    require(len(p.stdout)<=2*1024*1024,"ENVIRONMENT_LIMIT")
    lines=sorted(p.stdout.decode("utf-8").splitlines())
    require(len(lines)==len(set(lines)),"AMBIGUOUS_ENVIRONMENT")
    return sha(canon({"python":list(sys.version_info[:3]),"platform":sys.platform,"inventory":lines}))
def verify_installed(wheels):
    require(type(wheels) is dict and set(wheels)==set(PINS),"WHEEL_SET")
    require(not any(n==p or n.startswith(p+".") for n in sys.modules for _,p,_ in PINS.values()),"PREIMPORT_REQUIRED")
    descriptor=None
    for name,(version,package,expected) in PINS.items():
        wheel=Path(wheels[name])
        raw=read_regular(wheel)
        require(sha(raw)==expected,"WHEEL_DIGEST")
        ds=[d for d in metadata.distributions() if norm_name(d.metadata["Name"] or "")==name]
        require(len(ds)==1 and ds[0].version==version,"DISTRIBUTION_IDENTITY")
        d=ds[0]
        provenance=json.loads(d.read_text("direct_url.json") or "{}")
        require(provenance.get("archive_info",{}).get("hashes",{}).get("sha256")==expected,"DIRECT_PROVENANCE")
        with ZipFile(io.BytesIO(raw)) as z:
            names=z.namelist()
            require(z.testzip() is None and len(names)==len(set(names)),"WHEEL_INTEGRITY")
            records=[n for n in names if n.endswith(".dist-info/RECORD")]
            require(len(records)==1,"WHEEL_RECORD")
            rows=list(csv.reader(io.StringIO(z.read(records[0]).decode())))
            require(all(len(r)==3 for r in rows) and len(rows)==len(names) and {r[0] for r in rows}==set(names),"WHEEL_RECORD")
            for n,h,size in rows:
                safe_path(n)
                if n==records[0]:
                    require(not h and not size,"WHEEL_RECORD")
                    continue
                data=z.read(n)
                digest=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
                require(h=="sha256="+digest and size==str(len(data)),"WHEEL_RECORD")
                installed=Path(d.locate_file(n))
                require(installed.resolve().is_relative_to(Path(sys.prefix).resolve()) and read_regular(installed)==data,"INSTALLED_BYTES")
            root=Path(d.locate_file(package))
            spec=util.find_spec(package)
            require(spec is not None and Path(spec.origin).resolve()==(root/"__init__.py").resolve(),"IMPORT_ORIGIN")
            # Cached bytecode is not a claim of verified runtime code. Owner preflight
            # and future isolated process must account for interpreter/cache trust.
            actual={p.relative_to(root.parent).as_posix() for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
            require(actual=={n for n in names if n.startswith(package+"/")},"INSTALLED_INVENTORY")
            if name=="supervoid-engine-adv-001":
                eps=[e for e in metadata.entry_points(group="supervoid_engine.units") if e.name=="AE-SAU-001"]
                require(len(eps)==1 and eps[0].value=="supervoid_engine_adv_001:entry_point" and norm_name(eps[0].dist.metadata["Name"])==name,"ENTRY_POINT")
                descriptor=json.loads(z.read(package+"/objective.json"))
    return descriptor
