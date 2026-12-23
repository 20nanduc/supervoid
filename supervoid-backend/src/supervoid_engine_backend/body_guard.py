"""Bound and reject ambiguous project-create JSON before framework parsing.
This does not provide transport deadlines or general gateway protection.
"""
import json
from fastapi.responses import JSONResponse

MAX_BODY = 16384

def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate member")
        result[key] = value
    return result

def bad_constant(_):
    raise ValueError("nonfinite")

class ProjectBodyGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if not (scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == "/api/v1/projects"):
            return await self.app(scope, receive, send)
        async def reject(status, detail):
            await JSONResponse(status_code=status, content={"detail": detail},
                               headers={"Cache-Control":"no-store"})(scope, receive, send)
        types = [v.lower().strip() for k,v in scope.get("headers",[]) if k.lower()==b"content-type"]
        encodings = [v.lower().strip() for k,v in scope.get("headers",[]) if k.lower()==b"content-encoding"]
        if len(types)!=1 or types[0].split(b";",1)[0].strip()!=b"application/json" or encodings not in ([],[b"identity"]):
            return await reject(415, "JSON required")
        raw = bytearray()
        while True:
            msg=await receive()
            if msg["type"]=="http.disconnect":
                return
            chunk=msg.get("body",b"")
            if len(raw)+len(chunk)>MAX_BODY:
                return await reject(413,"request too large")
            raw.extend(chunk)
            if not msg.get("more_body",False):
                break
        try:
            json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=bad_constant)
        except (UnicodeError, ValueError, RecursionError):
            return await reject(400,"invalid JSON")
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered=True
                return {"type":"http.request","body":bytes(raw),"more_body":False}
            return await receive()
        return await self.app(scope,replay,send)
