"""Check that the development wheel payload matches the candidate source."""
import base64
import csv
from email import message_from_bytes
from hashlib import sha256
import io
import re
import tomllib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
PROJECT = tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf-8"))["project"]
VERSION = PROJECT["version"]
if not re.fullmatch(r"0[.]1[.]0[.]dev[0-9]+", VERSION):
    raise ValueError("expected application development version")
DIST = f"supervoid_application-{VERSION}.dist-info/"
WHEEL = ROOT / "dev-wheelhouse" / f"supervoid_application-{VERSION}-py3-none-any.whl"


def check_record(archive):
    record = DIST+"RECORD"
    rows = list(csv.reader(io.StringIO(archive.read(record).decode("utf-8"))))
    if len(rows)!=len(archive.namelist()) or {r[0] for r in rows}!=set(archive.namelist()):
        raise ValueError("wheel record inventory differs")
    for name, digest, size in rows:
        if name==record:
            if digest or size:
                raise ValueError("invalid self reference")
            continue
        body = archive.read(name)
        encoded = base64.urlsafe_b64encode(sha256(body).digest()).decode("ascii").rstrip("=")
        if digest!="sha256="+encoded or size!=str(len(body)):
            raise ValueError("invalid wheel record")


def main():
    source = ROOT / "src"
    package = source / "supervoid_application"
    expected = {p.relative_to(source).as_posix(): p.read_bytes() for p in package.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and not p.is_symlink()}
    if not expected or package.is_symlink() or any(p.is_symlink() for p in package.rglob("*")):
        raise ValueError("missing or linked source")
    if WHEEL.is_symlink() or WHEEL.parent.is_symlink():
        raise ValueError("linked wheel")
    with ZipFile(WHEEL) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or archive.testzip() is not None:
            raise ValueError("invalid wheel entries")
        allowed = {DIST+suffix for suffix in ("METADATA","WHEEL","RECORD","top_level.txt","entry_points.txt")}
        if set(names) != set(expected) | allowed:
            raise ValueError("unexpected wheel inventory")
        check_record(archive)
        payload = {n: archive.read(n) for n in names if n in expected}
        if payload != expected:
            raise ValueError("wheel payload does not match source")
        metadata = [n for n in names if n.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            raise ValueError("invalid wheel metadata")
        headers = message_from_bytes(archive.read(metadata[0]))
        if (headers.get_all("Name") != ["supervoid-application"] or headers.get_all("Version") != [VERSION]
                or headers.get_all("Requires-Dist") != PROJECT["dependencies"]
                or len(headers.get_all("Requires-Python",[])) != 1
                or sorted(headers["Requires-Python"].split(",")) != sorted(PROJECT["requires-python"].split(","))):
            raise ValueError("unexpected wheel identity or dependencies")
        scripts = PROJECT["scripts"]
        if (scripts != {"supervoid-preflight":"supervoid_application.preflight:main",
                        "supervoid-evidence":"supervoid_application.evidence_cli:main"}
                or archive.read(DIST+"entry_points.txt").decode().splitlines()!=[
                    "[console_scripts]", "supervoid-evidence = "+scripts["supervoid-evidence"],
                    "supervoid-preflight = "+scripts["supervoid-preflight"]]):
            raise ValueError("unexpected command entry point")
    print("APPLICATION DEVELOPMENT WHEEL SOURCE MATCH: PASS")


if __name__ == "__main__": main()
