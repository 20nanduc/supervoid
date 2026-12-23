"""Assemble the private Supervoid wheel release from qualified artifacts."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
PINS = {
    "supervoid_engine-1.0.0-py3-none-any.whl": "b599b9d72151a6261f8bcd0481e620c03e622fd1a270c0f0be2f6bc2dd86256f",
    "supervoid_engine_admission-0.1.1-py3-none-any.whl": "fc6c8a6b213ca7227c4e6d17e1ba21d29d04ba747d4c18b52a8701b124edfa05",
    "supervoid_engine_adv_001-0.1.0-py3-none-any.whl": "4521b259aafde28ce81239f3df045f2f31023188f9280cfe3cd252c5346a9185",
    "supervoid_engine_dev-0.1.16-py3-none-any.whl": "a0fcce3d8344f0498ca186d027b50fdced87496a9a3b30b2e223950d44df2ba5",
    "supervoid_engine_integration-0.1.1-py3-none-any.whl": "349c02b685ef058533509f553e5a145a13aef199dfc62cba3cb92a3b7fd989fb",
    "supervoid_engine_offline-0.1.3-py3-none-any.whl": "85867673271ea9c53fe6c5a36101512d4308684aad578820c318f2064f734e44",
    "supervoid_engine_ske-0.1.0-py3-none-any.whl": "70bbe978d232846cb1fecf02a65ba6dac15a4f8a894cf7df8a80f0df20bb9c46",
    "supervoid-0.1.3-py3-none-any.whl": "d7886dedf5e6033c377c6bf0fd533ef2f0b53e1facca01a43a4386e947b6861f",
}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--legacy", type=Path, required=True)
    p.add_argument("--entry", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    out = a.output.absolute()
    if out.exists() or out.is_relative_to(ROOT) or ROOT.is_relative_to(out):
        raise SystemExit("Use a new output directory outside the source root")
    data = {}
    for name, pin in PINS.items():
        path = (a.entry if name.startswith("supervoid-") else a.legacy) / name
        if path.is_symlink() or not path.is_file():
            raise SystemExit("Missing or linked wheel: " + name)
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != pin:
            raise SystemExit("Wheel hash mismatch: " + name)
        data[name] = raw
    out.mkdir(parents=True)
    (out / "wheelhouse").mkdir()
    for name, raw in data.items():
        (out / "wheelhouse" / name).write_bytes(raw)
    (out / "wheel-inventory.json").write_text(json.dumps(PINS, indent=2, sort_keys=True), encoding="utf-8")
    print("SUPERVOID RELEASE ASSEMBLY: PASS (8 verified wheels)")

if __name__ == "__main__":
    main()
