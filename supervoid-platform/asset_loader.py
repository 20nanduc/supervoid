"""Serve exact verified build bytes; preserve standalone API gate."""
from pathlib import Path
from hashlib import sha256
import re
from starlette.responses import Response,JSONResponse
MIME={".html":"text/html",".js":"text/javascript",".css":"text/css",".svg":"image/svg+xml",".png":"image/png",".ico":"image/x-icon",".woff":"font/woff",".woff2":"font/woff2",".webp":"image/webp",".jpg":"image/jpeg",".jpeg":"image/jpeg"}
CSP="default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
HEADERS={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Content-Security-Policy":CSP}
def load_assets(dist,expected=None):
    if not dist.is_dir() or dist.is_symlink() or getattr(dist,"is_junction",lambda:False)():raise ValueError("dist root")
    out={}
    for p in dist.rglob("*"):
        if p.is_symlink() or getattr(p,"is_junction",lambda:False)():raise ValueError("linked dist")
        if not p.is_file():continue
        n=p.relative_to(dist).as_posix()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",n) or p.suffix not in MIME or (p.suffix==".html" and n!="index.html"):raise ValueError("asset name/type")
        if p.stat().st_size>10_000_000:raise ValueError("asset size")
        out[n]=p.read_bytes()
    if len(out)>100 or sum(map(len,out.values()))>30_000_000 or "index.html" not in out or not any(n.startswith("assets/") and n.endswith(".js") for n in out):raise ValueError("dist bounds")
    digests={n:sha256(b).hexdigest() for n,b in out.items()}
    if expected is not None and expected!=digests:raise ValueError("build drift")
    return out,digests
