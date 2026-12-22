"""L3.3 private distribution boundary. Synthetic catalogue only; no publishing."""
from base64 import b64decode
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from html import escape
from types import MappingProxyType
import json
import re
import time
from fastapi import FastAPI, Request
from fastapi.responses import Response, HTMLResponse, JSONResponse

MAX_FILE = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
NAME = re.compile(r"atlas-fixture-[a-z0-9]+(?:-[a-z0-9]+)*\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
CID = re.compile(r"[0-9a-f]{32}\Z")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}\Z")

def require(ok):
    if not ok:
        raise ValueError("invalid registry configuration")

def match(pattern, value):
    return type(value) is str and len(value) <= 160 and pattern.fullmatch(value) is not None

def digest(raw):
    return sha256(raw).hexdigest()

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")

def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result)
        result[k] = v
    return result

@dataclass(frozen=True)
class Release:
    name: str
    version: str
    filename: str
    sha256: str
    body: bytes

@dataclass(frozen=True)
class Catalogue:
    _by_name: object
    _by_file: object
    manifest_digest: str

    @classmethod
    def load(cls, manifest, approved_digest, blobs):
        # Exact externally approved canonical manifest; published bytes are copied
        # into immutable memory. No URL, arbitrary path, extraction, or installer.
        require(type(manifest) is bytes and len(manifest) <= 65536)
        require(match(HEX, approved_digest) and compare_digest(digest(manifest), approved_digest))
        try:
            m = json.loads(manifest, object_pairs_hook=unique)
            require(type(m) is dict and set(m) == {"schema", "mode", "releases"}
                    and type(m["schema"]) is int and m["schema"] == 1 and m["mode"] == "synthetic-only")
            require(canonical(m) == manifest)
        except (ValueError, UnicodeError, TypeError, RecursionError):
            raise ValueError("invalid manifest") from None
        require(type(blobs) is dict and type(m["releases"]) is list and 0 < len(m["releases"]) <= 64)
        by_name, by_file = {}, {}
        total = 0
        for item in m["releases"]:
            require(type(item) is dict and set(item) == {"name", "version", "filename", "sha256", "size"})
            name, version, filename, pin, size = (item[k] for k in ("name","version","filename","sha256","size"))
            require(match(NAME,name) and match(VERSION,version) and match(HEX,pin))
            require(filename == f"{name.replace('-', '_')}-{version}-py3-none-any.whl")
            require(type(size) is int and 0 < size <= MAX_FILE and filename not in by_file)
            body = blobs.get(filename)
            require(type(body) is bytes and len(body) == size and compare_digest(digest(body), pin))
            total += size
            require(total <= MAX_TOTAL)
            rel = Release(name, version, filename, pin, body)
            by_file[filename] = rel
            by_name.setdefault(name, []).append(rel)
        require(set(blobs) == set(by_file))
        return cls(MappingProxyType({k:tuple(sorted(v,key=lambda r:r.filename)) for k,v in by_name.items()}),
                   MappingProxyType(by_file), approved_digest)

@dataclass(frozen=True)
class Grant:
    credential_id: str
    secret_digest: str
    packages: frozenset[str]
    expires_at: int
    enabled: bool = True

@dataclass(frozen=True)
class DeliveryReceipt:
    credential_id: str
    name: str
    filename: str
    sha256: str
    manifest_digest: str
    authorized_at: int
    event: str = "download.authorized"

class Denied(Exception):
    pass

class Unavailable(Exception):
    pass

class DistributionAccess:
    """Trusted host directory returns current grant per request; no minting API."""
    def __init__(self, lookup, audit, clock=time.time):
        require(callable(lookup) and callable(audit) and callable(clock))
        self._lookup, self._audit, self._clock = lookup, audit, clock

    def authenticate(self, headers):
        if len(headers) != 1 or len(headers[0]) > 180:
            raise Denied()
        try:
            scheme, token = headers[0].split(" ", 1)
            if scheme.lower() != "basic":
                raise ValueError()
            raw = b64decode(token, validate=True).decode("ascii")
            cid, secret = raw.split(":", 1)
            if not match(CID,cid) or not match(HEX,secret):
                raise ValueError()
        except (TypeError, ValueError, UnicodeError):
            raise Denied() from None
        try:
            g = self._lookup(cid)
            now = int(self._clock())
        except Exception:
            raise Unavailable() from None
        if g is None:
            raise Denied()
        if (type(g) is not Grant or g.credential_id != cid or not match(HEX,g.secret_digest)
            or type(g.packages) is not frozenset or len(g.packages)>64 or not all(match(NAME,p) for p in g.packages)
            or type(g.expires_at) is not int or type(g.enabled) is not bool):
            raise Unavailable()
        if not g.enabled or now >= g.expires_at or not compare_digest(digest(secret.encode("ascii")),g.secret_digest):
            raise Denied()
        return g, now

    def admit(self,g,now,release,catalogue):
        try:
            ok = self._audit(DeliveryReceipt(g.credential_id,release.name,release.filename,
                            release.sha256,catalogue.manifest_digest,now))
        except Exception:
            raise Unavailable() from None
        if ok is not True:
            raise Unavailable()

def page(anchors):
    return HTMLResponse("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
                        "<title>ATLAS private packages</title></head><body>"
                        + "".join(f'<a href="{escape(h,quote=True)}">{escape(t)}</a>\n' for h,t in anchors)
                        + "</body></html>")

def build_registry_app(*, catalogue=None, access=None):
    if (catalogue is None) != (access is None):
        raise ValueError("complete registry composition required")
    if catalogue is not None:
        require(type(catalogue) is Catalogue and type(access) is DistributionAccess)
    app = FastAPI(title="ATLAS Registry (synthetic candidate)",docs_url=None,redoc_url=None,
                  openapi_url=None,redirect_slashes=False,debug=False)

    @app.middleware("http")
    async def headers(request, call_next):
        r = await call_next(request)
        r.headers["Cache-Control"] = "no-store"
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Vary"] = "Authorization"
        return r

    def error(status, msg, **kw):
        return JSONResponse({"detail":msg},status_code=status,**kw)

    def auth(request):
        if catalogue is None:
            return error(503,"registry unavailable")
        # Reject query-based credentials/config and alternate paths; no redirects.
        if request.url.query:
            return error(400,"invalid request")
        try:
            return access.authenticate(request.headers.getlist("authorization"))
        except Denied:
            return error(401,"authentication required",headers={"WWW-Authenticate":'Basic realm="ATLAS packages"'})
        except Unavailable:
            return error(503,"registry unavailable")

    @app.get("/health/live")
    def live():
        return {"mode":"L33_LOCKED" if catalogue is None else "L33_SYNTHETIC",
                "release_authorized":False,"execution_authorized":False}

    @app.get("/simple/")
    def root(request: Request):
        a = auth(request)
        if isinstance(a,Response): return a
        g,_ = a
        return page([(name+"/",name) for name in sorted(set(catalogue._by_name)&g.packages)])

    @app.get("/simple/{name}/")
    def project(name: str, request: Request):
        a = auth(request)
        if isinstance(a,Response): return a
        g,_ = a
        if name not in g.packages or name not in catalogue._by_name:
            return error(404,"package not found")
        return page([(f"../../files/{r.filename}#sha256={r.sha256}",r.filename)
                     for r in catalogue._by_name[name]])

    @app.get("/files/{filename}")
    def file(filename: str, request: Request):
        a = auth(request)
        if isinstance(a,Response): return a
        g, now = a
        release = catalogue._by_file.get(filename)
        if release is None or release.name not in g.packages:
            return error(404,"package not found")
        if digest(release.body) != release.sha256:
            return error(503,"registry unavailable")
        try:
            access.admit(g,now,release,catalogue)
        except Unavailable:
            return error(503,"registry unavailable")
        return Response(release.body,media_type="application/octet-stream",
                        headers={"Content-Disposition":f'attachment; filename="{release.filename}"'})
    return app

app = build_registry_app()
