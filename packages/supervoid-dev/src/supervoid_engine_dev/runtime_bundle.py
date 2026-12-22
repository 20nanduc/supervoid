"""Portable qualified build-context transport; not an image or execution authority."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .platform import checked, need, verify_build

MAX_ARCHIVE = 32 * 1024 * 1024
MAX_CONTENT = 128 * 1024 * 1024
MAX_MEMBERS = 512
RESERVED = {"CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _members(z):
    rows = z.infolist()
    need(0 < len(rows) <= MAX_MEMBERS, "runtime bundle entry count")
    need(sum(r.file_size for r in rows) <= MAX_CONTENT, "runtime bundle expanded size")
    files, nodes = set(), {}
    for r in rows:
        n = r.filename
        p = PurePosixPath(n)
        need(r.orig_filename == n and not r.is_dir() and not p.is_absolute() and n == p.as_posix()
             and all(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", k)
                     and k not in (".", "..") and not k.endswith(".")
                     and k.split(".")[0].upper() not in RESERVED for k in p.parts)
             and len(n) <= 240 and
             (n == "build-receipt.json" or (len(p.parts) > 1 and p.parts[0] == "context")),
             "unsafe runtime bundle member")
        need(stat.S_IFMT(r.external_attr >> 16) in (0, stat.S_IFREG)
             and not r.flag_bits & 1 and r.compress_type in (0, ZIP_DEFLATED),
             "runtime bundle member type")
        need(n.casefold() not in files, "duplicate runtime bundle member")
        files.add(n.casefold())
        for i in range(1, len(p.parts) + 1):
            node = "/".join(p.parts[:i])
            val = (node, i == len(p.parts))
            need(nodes.setdefault(node.casefold(), val) == val, "runtime bundle path collision")
    need("build-receipt.json" in files, "missing build receipt")
    return rows


@contextmanager
def open_bundle(archive, expected_sha256):
    """Yield a temporary verified build root. Never launch Docker here."""
    need(isinstance(expected_sha256, str)
         and re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is not None,
         "independent runtime bundle SHA256 required")
    p = checked(archive, "file")
    with p.open("rb") as f:
        raw = f.read(MAX_ARCHIVE + 1)
    need(len(raw) <= MAX_ARCHIVE and sha256(raw).hexdigest() == expected_sha256,
         "runtime bundle integrity")
    with ZipFile(BytesIO(raw)) as z:
        rows = _members(z)
        # Read the exact hashed bytes, never reopen the input after validation.
        with TemporaryDirectory(prefix="atlas-runtime-") as tmp:
            root = Path(tmp)
            for r in rows:
                target = root.joinpath(*PurePosixPath(r.filename).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                data = z.read(r)
                need(len(data) == r.file_size, "runtime bundle entry size")
                with target.open("xb") as f:
                    f.write(data)
            verify_build(root)
            yield root


def package_bundle(build_root, output):
    """Package only verified context/receipt; return SHA256 for independent delivery."""
    root = checked(build_root, "dir")
    ctx = verify_build(root)
    out = Path(output).absolute()
    checked(out.parent, "dir")
    need(not out.exists() and not out.is_symlink() and not out.is_relative_to(root),
         "new external runtime bundle destination required")
    paths = [root / "build-receipt.json", *(p for p in ctx.rglob("*") if p.is_file())]
    need(len(paths) <= MAX_MEMBERS, "runtime bundle entry count")
    stream = BytesIO()
    total = 0
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        for p in sorted(paths):
            checked(p, "file")
            with p.open("rb") as f:
                data = f.read(MAX_CONTENT - total + 1)
            total += len(data)
            need(total <= MAX_CONTENT, "runtime bundle expanded size")
            z.writestr(p.relative_to(root).as_posix(), data)
    raw = stream.getvalue()
    need(len(raw) <= MAX_ARCHIVE, "runtime bundle size")
    pin = sha256(raw).hexdigest()
    # Verify the exact bytes before returning a delivery artifact.
    with TemporaryDirectory(prefix="atlas-bundle-check-") as tmp:
        trial = Path(tmp) / "bundle.zip"
        trial.write_bytes(raw)
        with open_bundle(trial, pin):
            pass
    with out.open("xb") as f:
        f.write(raw)
    return pin
