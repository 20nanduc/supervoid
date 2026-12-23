"""Build Supervoid wheels into a new external directory. No publishing."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "supervoid-engine": "1.0.0",
    "supervoid-engine-ske": "0.1.0",
    "supervoid-engine-adv-001": "0.1.0",
    "supervoid-engine-integration": "0.1.1",
    "supervoid-engine-admission": "0.1.1",
    "supervoid-engine-offline": "0.1.3",
    "supervoid-engine-dev": "0.1.16",
    "supervoid": "0.2.0",
}
FROZEN = {}  # Stage 9 frozen artifacts remain in the reference archive.
OFFLINE = ("supervoid-engine", "supervoid-engine-ske",
           "supervoid-engine-adv-001", "supervoid-engine-offline")

def source(name):
    if name == "supervoid":
        return ROOT / "packages/supervoid"
    if name == "supervoid-engine":
        return ROOT / "supervoid-core"
    return ROOT / "packages" / name.replace("supervoid-engine-", "supervoid-", 1)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists() or out.is_relative_to(ROOT) or ROOT.is_relative_to(out):
        raise SystemExit("Choose a new output directory outside the repository")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        wheels = stage / "wheelhouse"
        wheels.mkdir()
        for name, version in PINS.items():
            src = source(name)
            meta = tomllib.loads((src / "pyproject.toml").read_text(encoding="utf-8"))["project"]
            if (meta["name"], meta["version"]) != (name, version):
                raise ValueError("Metadata mismatch: " + name)
            project = stage / "sources" / name
            project.mkdir(parents=True)
            shutil.copy2(src / "pyproject.toml", project)
            for p in (src / "src").rglob("*"):
                if p.is_symlink():
                    raise ValueError("Linked source refused")
                if p.is_file() and not any(x == "__pycache__" or x.endswith(".egg-info") for x in p.parts):
                    target = project / p.relative_to(src)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
            subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "--isolated",
                            "wheel", "--no-index", "--no-deps", "--no-build-isolation",
                            "--wheel-dir", str(wheels), str(project)], check=True)
        inventory = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(wheels.glob("*.whl"))}
        if len(inventory) != len(PINS):
            raise ValueError("Unexpected wheel count")
        locks = []
        for name in OFFLINE:
            filename = name.replace("-", "_") + "-" + PINS[name] + "-py3-none-any.whl"
            locks.append(f"{name}=={PINS[name]} --hash=sha256:{inventory[filename]}")
        (stage / "wheel-inventory.json").write_text(json.dumps(inventory, indent=2, sort_keys=True), encoding="utf-8")
        (stage / "offline-requirements.txt").write_bytes(("\n".join(locks) + "\n").encode())
        out.parent.mkdir(parents=True, exist_ok=True)
        out.mkdir()
        shutil.copytree(wheels, out / "wheelhouse")
        for filename in ("wheel-inventory.json", "offline-requirements.txt"):
            shutil.copy2(stage / filename, out / filename)
    print("SUPERV0ID WHEEL BUILD: PASS")

if __name__ == "__main__":
    main()
