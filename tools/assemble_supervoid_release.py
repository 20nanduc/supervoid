"""Assemble one pinned eight-wheel candidate into a new external folder."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = "7ad579d969f7452f145f214462d569b89a8a6acd71f1cf255bca149ebca8e920"
LOCK = "a5ee1a93ab0c3d1184b8731bc2848228cd36ac27ef6fe088d47244d910cfbb32"


def checked(path, pin):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or linked file: " + path.name)
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("Changed file: " + path.name)
    return data


def assemble(source, destination):
    out = destination.resolve()
    if (destination.is_symlink() or destination.is_junction() or out.exists()
            or out.is_relative_to(ROOT) or out.is_relative_to(source.resolve())):
        raise ValueError("Choose a fresh destination outside the source and input")
    folder = source / "wheelhouse"
    for p in (source, folder):
        if p.is_symlink() or p.is_junction() or not p.is_dir():
            raise ValueError("Missing or linked input")
    inventory = checked(source / "wheel-inventory.json", INVENTORY)
    lock = checked(source / "offline-requirements.txt", LOCK)
    pins = json.loads(inventory)
    if len(pins) != 8 or {p.name for p in folder.iterdir()} != set(pins):
        raise ValueError("Unexpected wheel set")
    payload = {name: checked(folder / name, pin) for name, pin in pins.items()}
    out.mkdir(parents=True)
    (out / "wheelhouse").mkdir()
    for name, data in payload.items():
        (out / "wheelhouse" / name).write_bytes(data)
    (out / "wheel-inventory.json").write_bytes(inventory)
    (out / "offline-requirements.txt").write_bytes(lock)
    print("Candidate assembled. All eight wheel hashes and offline lock verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assemble(args.input, args.output)
