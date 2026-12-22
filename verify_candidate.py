"""Check repository layout and release wheel hashes without executing code."""
import hashlib
import json
from pathlib import Path
root = Path(__file__).resolve().parent

def main():
    for name in ("supervoid-core", "supervoid-backend", "supervoid-frontend",
                 "supervoid-platform", "packages/supervoid"):
        if not (root / name).is_dir():
            raise ValueError("Missing directory: " + name)
    inventory = json.loads((root / "release/wheel-inventory.json").read_text())
    folder = root / "release/wheelhouse"
    if len(inventory) != 8 or {p.name for p in folder.iterdir()} != set(inventory):
        raise ValueError("Wheel inventory mismatch")
    for name, digest in inventory.items():
        if Path(name).name != name or hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Wheel hash mismatch")
    print("LAYOUT AND RELEASE WHEELS: PASS")

if __name__ == "__main__":
    main()
