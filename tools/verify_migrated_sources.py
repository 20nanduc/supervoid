"""Verify draft wheel payloads against the migrated source tree."""
from pathlib import Path
from zipfile import ZipFile
from email import message_from_bytes
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "supervoid": "packages/supervoid",
    "supervoid-engine": "supervoid-core",
    "supervoid-engine-ske": "packages/supervoid-ske",
    "supervoid-engine-adv-001": "packages/supervoid-adv-001",
    "supervoid-engine-admission": "packages/supervoid-admission",
    "supervoid-engine-integration": "packages/supervoid-integration",
    "supervoid-engine-dev": "packages/supervoid-dev",
    "supervoid-engine-offline": "packages/supervoid-offline",
}
def main():
    inventory = json.loads((ROOT / "release/wheel-inventory.json").read_text())
    seen = set()
    for filename, digest in inventory.items():
        if Path(filename).name != filename:
            raise ValueError("Invalid wheel path")
        wheel = ROOT / "release/wheelhouse" / filename
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
            raise ValueError("Wheel hash mismatch")
        with ZipFile(wheel) as z:
            names = z.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Duplicate wheel entries")
            metadata = [n for n in names if n.endswith(".dist-info/METADATA")]
            if len(metadata) != 1:
                raise ValueError("Invalid metadata")
            name = message_from_bytes(z.read(metadata[0]))["Name"]
            if name not in SOURCES or name in seen:
                raise ValueError("Unexpected distribution")
            seen.add(name)
            src = ROOT / SOURCES[name] / "src"
            payload = {n for n in names if not n.split("/")[0].endswith(".dist-info")}
            expected = {p.relative_to(src).as_posix() for p in src.rglob("*")
                        if p.is_file() and "__pycache__" not in p.parts}
            if payload != expected:
                raise ValueError(f"Payload inventory mismatch: {name}: {payload ^ expected}")
            for member in payload:
                if z.read(member) != (src / member).read_bytes():
                    raise ValueError(f"Source mismatch: {name}: {member}")
            print(name, "source match PASS")
    if seen != set(SOURCES):
        raise ValueError("Missing distribution")
if __name__ == "__main__":
    main()
