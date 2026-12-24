"""Build Supervoid wheels into a new external directory. No publishing."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os
from zipfile import ZipFile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "supervoid-engine": "1.0.0",
    "supervoid-engine-ske": "0.1.1",
    "supervoid-engine-adv-001": "0.1.1",
    "supervoid-engine-integration": "0.1.2",
    "supervoid-engine-admission": "0.1.2",
    "supervoid-engine-offline": "0.1.4",
    "supervoid-engine-dev": "0.1.18",
    "supervoid": "0.2.1rc2",
}
FROZEN = {"supervoid-engine": "1e7c2da0410a0482f70119ce2c7fd01e9e1cd6866c60a8584abe2c0ceebd8e2a"}
CORE_METADATA = "118701534dcd8ac7656a331751217e3185faf38866aaa8d19650ca66e5196fed"

def need(value, message):
    if not value:
        raise RuntimeError(message)

def snapshot(src):
    result = {"pyproject.toml": (src / "pyproject.toml").read_bytes()}
    for path in (src / "src").rglob("*"):
        need(not path.is_symlink(), "linked source")
        if path.is_file() and not any(part == "__pycache__" or part.endswith(".egg-info") for part in path.parts):
            result[path.relative_to(src).as_posix()] = path.read_bytes()
    return result

def frozen_bytes(folder, name, source_files):
    filename = name.replace("-", "_") + "-" + PINS[name] + "-py3-none-any.whl"
    path = folder / filename
    need(path.is_file() and not path.is_symlink(), "missing or linked frozen artifact")
    raw = path.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == FROZEN[name], "frozen digest changed")
    need(hashlib.sha256(source_files["pyproject.toml"]).hexdigest() == CORE_METADATA, "core metadata changed")
    from io import BytesIO
    with ZipFile(BytesIO(raw)) as z:
        payload = {"src/" + n: z.read(n) for n in z.namelist() if not n.split("/")[0].endswith(".dist-info")}
    need(payload == {n:v for n,v in source_files.items() if n.startswith("src/")}, "frozen source changed")
    return filename, raw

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
            if name in FROZEN:
                filename, raw = frozen_bytes(ROOT / "release/wheelhouse", name, snapshot(src))
                (wheels / filename).write_bytes(raw)
                continue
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
                            "--wheel-dir", str(wheels), str(project)], check=True,
                           env={**os.environ, "SOURCE_DATE_EPOCH": "1767225600"})
        inventory = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(wheels.glob("*.whl"))}
        if len(inventory) != len(PINS):
            raise ValueError("Unexpected wheel count")
        locks = []
        for name in OFFLINE:
            filename = name.replace("-", "_") + "-" + PINS[name] + "-py3-none-any.whl"
            locks.append(f"{name}=={PINS[name]} --hash=sha256:{inventory[filename]}")
        (stage / "wheel-inventory.json").write_text(json.dumps(inventory, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
        (stage / "offline-requirements.txt").write_bytes(("\n".join(locks) + "\n").encode())
        for item in ("wheel-inventory.json", "offline-requirements.txt"):
            need((stage / item).read_bytes() == (ROOT / "release" / item).read_bytes(),
                 "Rebuild differs from pinned candidate: " + item)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.mkdir()
        shutil.copytree(wheels, out / "wheelhouse")
        for filename in ("wheel-inventory.json", "offline-requirements.txt"):
            shutil.copy2(stage / filename, out / filename)
    print("SUPERVOID WHEEL BUILD: PASS")

if __name__ == "__main__":
    main()
