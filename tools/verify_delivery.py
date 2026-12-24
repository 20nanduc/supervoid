"""Read-only verification of a candidate ZIP against an independently supplied hash."""
import argparse,json,re,stat
from hashlib import sha256
from pathlib import Path,PurePosixPath
from zipfile import ZipFile
def need(ok,label):
    if not ok:raise ValueError(label)
def digest(b):return sha256(b).hexdigest()
def verify(path,pin):
    need(re.fullmatch("[0-9a-f]{64}",pin) is not None,"expected SHA256")
    need(path.is_file() and not path.is_symlink() and path.stat().st_size<=20*1024*1024,"archive boundary")
    need(digest(path.read_bytes())==pin,"archive hash")
    with ZipFile(path) as z:
        rows=z.infolist();names=set();folded=set()
        need(len(rows)<=1000 and sum(r.file_size for r in rows)<=100*1024*1024,"archive bound")
        for r in rows:
            n=r.filename;p=PurePosixPath(n)
            need(not r.is_dir() and not p.is_absolute() and n==p.as_posix() and all(
                re.fullmatch(r"[A-Za-z0-9_.-]+",k) and k not in (".","..") and not k.endswith(".")
                and k.split(".")[0].upper() not in {"CON","PRN","AUX","NUL",*[f"COM{i}" for i in range(1,10)],*[f"LPT{i}" for i in range(1,10)]}
                for k in p.parts),"unsafe member")
            need(n not in names and n.casefold() not in folded and stat.S_IFMT(r.external_attr>>16) in (0,stat.S_IFREG) and not r.flag_bits&1,"duplicate/link/encryption")
            names.add(n);folded.add(n.casefold())
        need(z.testzip() is None,"ZIP CRC")
        m=json.loads(z.read("source-manifest.json"))
        need(m.get("format")=="supervoid-i01-v1","delivery format")
        source=m["source_sha256"]
        wheels=m["wheel_sha256"]
        need(set(m["extra_sha256"])=={"changes.patch", "program/Supervoid_Resume_I01.md",
            "program/Supervoid_Development_and_Research_Plan.md", "program/Supervoid_Production_Audit_and_Plan.md",
            "program/Supervoid_Acceptance_Register.csv", "program/Supervoid_Carry_Forward_Checklist.html",
            "program/I01-checkpoint.json"},"delivery extras")
        need(all(k.endswith(".whl") and "/" not in k for k in wheels),"wheel names")
        need(not any(k.endswith(".whl") for k in source),"unexpected source wheel")
        expected={"supervoid/"+n:h for n,h in source.items()}|{
            "supervoid/release/wheelhouse/"+n:h for n,h in wheels.items()}|m["extra_sha256"]
        need(names==set(expected)|{"source-manifest.json"},"inventory")
        need(len(source)==m["source_file_count"] and len(wheels)==8,"source/wheel count")
        for n,h in expected.items():need(digest(z.read(n))==h,"member digest: "+n)
        inv=z.read("supervoid/release/wheel-inventory.json")
        need(digest(inv)=="5803c1e172b793df37bdee83b5e0e3a8017413e194b58f42083b18546112eb80"
             and json.loads(inv)==wheels,"candidate inventory")
        need(m["promotion_authorized"] is False and m["execution_authorized"] is False,"release boundary")
        print(f"ARCHIVE VERIFIED: {len(rows)} entries, {len(source)} source files, 8 wheels, qualification only")
        return m
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archive",type=Path);p.add_argument("--expected",required=True)
    a=p.parse_args();verify(a.archive,a.expected.lower())
