"""Bounded JSON codec. Raw and canonical digests have distinct meanings."""
import hashlib
import json

MAX_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 32
MAX_ITEMS = 4096
MAX_STRING = 8192


class ValidationError(ValueError):
    """Stable code and schema path only; never includes supplied values."""
    def __init__(self, code="INVALID_SNAPSHOT", path="$"):
        self.code, self.path = code, path
        super().__init__(f"{code}: {path}")


def fail(path="$", code="INVALID_SNAPSHOT"):
    raise ValidationError(code, path)


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            fail()
        out[key] = value
    return out


def _bad_number(_):
    fail()


def _int(token):
    if len(token) > 20:
        fail()
    n = int(token)
    if not -(2**63) <= n < 2**63:
        fail()
    return n


def validate_tree(value, depth=0):
    if depth > MAX_DEPTH:
        fail()
    t = type(value)
    if t is str:
        if len(value) > MAX_STRING or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
            fail()
    elif t is int:
        if not -(2**63) <= value < 2**63:
            fail()
    elif t is bool:
        pass
    elif t in (list, dict):
        if len(value) > MAX_ITEMS:
            fail()
        if t is dict:
            for k, v in value.items():
                if type(k) is not str:
                    fail()
                validate_tree(k, depth + 1)
                validate_tree(v, depth + 1)
        else:
            for v in value:
                validate_tree(v, depth + 1)
    else:
        fail()


def canonical(value):
    validate_tree(value)
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(raw) > MAX_BYTES:
        fail()
    return raw


def decode(raw):
    if type(raw) is not bytes or len(raw) > MAX_BYTES or raw.startswith(b"\xef\xbb\xbf"):
        fail()
    try:
        value = json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=_pairs,
                           parse_int=_int, parse_float=_bad_number, parse_constant=_bad_number)
        canonical(value)
        return value
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        fail()


def digest(value):
    return raw_digest(canonical(value))


def raw_digest(raw):
    return hashlib.sha256(raw).hexdigest()


def setlike(values):
    keyed = [(canonical(v), v) for v in values]
    if len({k for k, _ in keyed}) != len(keyed):
        fail()
    return [v for _, v in sorted(keyed, key=lambda pair: pair[0])]
