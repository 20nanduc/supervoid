"""Check that the development wheel payload matches the candidate source."""
from email import message_from_bytes
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
WHEEL = ROOT / "dev-wheelhouse" / "supervoid_application-0.1.0.dev3-py3-none-any.whl"


def main():
    source = ROOT / "src"
    package = source / "supervoid_application"
    expected = {p.relative_to(source).as_posix(): p.read_bytes() for p in package.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and not p.is_symlink()}
    if not expected or package.is_symlink() or any(p.is_symlink() for p in package.rglob("*")):
        raise ValueError("missing or linked source")
    with ZipFile(WHEEL) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or archive.testzip() is not None:
            raise ValueError("invalid wheel entries")
        payload = {n: archive.read(n) for n in names if ".dist-info/" not in n}
        if payload != expected:
            raise ValueError("wheel payload does not match source")
        metadata = [n for n in names if n.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            raise ValueError("invalid wheel metadata")
        headers = message_from_bytes(archive.read(metadata[0]))
        if headers.get("Name") != "supervoid-application" or headers.get("Version") != "0.1.0.dev3":
            raise ValueError("unexpected wheel identity")
    print("APPLICATION DEVELOPMENT WHEEL SOURCE MATCH: PASS")


if __name__ == "__main__": main()
