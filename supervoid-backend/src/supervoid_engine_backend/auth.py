"""Human portal authentication and bounded in-process loopback browser sessions. No token issuer or network."""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol
from urllib.parse import urlsplit
import base64
from hashlib import sha256
import json
import re
import secrets
import threading
import time
import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from .projects import HumanPrincipal

MAX_TOKEN=8192
SCOPES=frozenset({"projects:read","projects:write"})
BROWSER_LIFETIME=8*60*60
MAX_BROWSER_SESSIONS=128
class Unauthenticated(Exception): pass
class Forbidden(Exception): pass
class AuthUnavailable(Exception): pass

def label(value,maximum=128):
    if type(value) is not str or not 1<=len(value)<=maximum or not value.isascii() or any(not 33<=ord(c)<=126 for c in value):
        raise ValueError("invalid identity label")
    return value

@dataclass(frozen=True,slots=True)
class Binding:
    principal: HumanPrincipal
    role: str
    def __post_init__(self):
        if type(self.principal) is not HumanPrincipal or self.role not in ("developer","reader"):
            raise ValueError("invalid binding")

class Directory(Protocol):
    def resolve(self,issuer:str,subject:str,token_id:str)->Binding|None: ...

def pairs(items):
    result={}
    for k,v in items:
        if k in result:raise ValueError("duplicate JSON")
        result[k]=v
    return result

def invalid_constant(_):raise ValueError("nonfinite JSON")

def segment(raw):
    if not re.fullmatch(r"[A-Za-z0-9_-]+",raw):raise ValueError("invalid compact encoding")
    decoded=base64.urlsafe_b64decode(raw+"="*((-len(raw))%4))
    if base64.urlsafe_b64encode(decoded).decode().rstrip("=")!=raw:raise ValueError("noncanonical encoding")
    return decoded

def strict_object(raw):
    data=json.loads(segment(raw).decode("utf-8"),object_pairs_hook=pairs,parse_constant=invalid_constant)
    if type(data) is not dict:raise ValueError("invalid JSON object")
    return data

@dataclass(frozen=True,slots=True)
class TokenPolicy:
    issuer:str
    audience:str
    client_id:str
    public_keys:object
    max_lifetime:int=300
    def __post_init__(self):
        parsed=urlsplit(label(self.issuer,512))
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("configured HTTPS issuer required")
        label(self.audience,256);label(self.client_id,256)
        if type(self.max_lifetime) is not int or not 1<=self.max_lifetime<=300:
            raise ValueError("invalid token lifetime")
        if type(self.public_keys) is not dict or not 1<=len(self.public_keys)<=8:
            raise ValueError("explicit pinned key set required")
        keys={}
        for kid,pem in self.public_keys.items():
            label(kid)
            if type(pem) is not bytes or not 1<=len(pem)<=8192:raise ValueError("invalid public key")
            key=load_pem_public_key(pem)
            if not isinstance(key,RSAPublicKey) or not 2048<=key.key_size<=4096:
                raise ValueError("RSA public key required")
            keys[kid]=key
        object.__setattr__(self,"public_keys",MappingProxyType(keys))

class HumanAccess:
    """Validate a narrow access-token profile using PyJWT and pinned RSA public keys.
    Directory lookup is per request, not a cache; never trust roles/org from claims.
    """
    def __init__(self,policy:TokenPolicy,directory:Directory):
        if type(policy) is not TokenPolicy:raise ValueError("explicit policy required")
        self._policy=policy
        self._directory=directory
        self._lock=threading.RLock()
        self._sessions={}
        self._exchanged={}

    def _token(self,authorization):
        # Verify signed CLI credential before any browser session is created.
        p=self._policy
        try:
            if type(authorization) is not list or len(authorization)!=1 or type(authorization[0]) is not str:
                raise ValueError("one authorization header required")
            scheme,sep,token=authorization[0].partition(" ")
            if scheme.lower()!="bearer" or not sep or not 1<=len(token)<=MAX_TOKEN:
                raise ValueError("invalid authorization")
            h,b,s=token.split(".")
            header=strict_object(h);claims=strict_object(b);segment(s)
            if set(header)!={"alg","typ","kid"} or header["alg"]!="RS256" or header["typ"]!="at+jwt":
                raise ValueError("wrong token profile")
            key=p.public_keys.get(label(header["kid"]))
            if key is None:raise ValueError("unknown key")
            # Exact integer typing avoids permissive NumericDate coercion.
            for k in ("iat","nbf","exp"):
                if type(claims.get(k)) is not int or not 0<claims[k]<2**53:
                    raise ValueError("invalid timestamp")
            if not claims["iat"]<=claims["nbf"]<claims["exp"] or claims["exp"]-claims["iat"]>p.max_lifetime:
                raise ValueError("invalid lifetime")
            verified=jwt.decode(token,key,algorithms=["RS256"],issuer=p.issuer,audience=p.audience,
                leeway=0,options={"require":["iss","aud","sub","client_id","iat","nbf","exp","jti","scope"],
                                  "strict_aud":True})
            if verified["client_id"]!=p.client_id or verified["aud"]!=p.audience:
                raise ValueError("wrong client or audience")
            subject=label(verified["sub"]);jti=label(verified["jti"])
            scopes=verified["scope"]
            if type(scopes) is not str:raise ValueError("invalid scopes")
            parts=scopes.split(" ")
            if len(parts)!=len(set(parts)) or not set(parts)<=SCOPES or "projects:read" not in parts:
                raise ValueError("wrong scope profile")
        except (ValueError,TypeError,KeyError,RecursionError,jwt.PyJWTError):
            raise Unauthenticated() from None
        return subject,jti,frozenset(parts),verified["exp"]

    def _principal(self,subject,jti,parts,action):
        if action not in SCOPES:raise Forbidden()
        try:
            binding=self._directory.resolve(self._policy.issuer,subject,jti)
        except Exception:
            raise AuthUnavailable() from None
        if binding is None:raise Unauthenticated()
        if type(binding) is not Binding:raise AuthUnavailable()
        if action not in parts or (action=="projects:write" and binding.role!="developer"):
            raise Forbidden()
        return binding.principal

    def authenticate(self,authorization:list[str],action:str)->HumanPrincipal:
        if action not in SCOPES:raise Forbidden()
        # The loopback transport alone translates a validated cookie to this
        # internal header; externally supplied AtlasBrowser headers are refused.
        if type(authorization) is list and len(authorization)==1 and type(authorization[0]) is str and authorization[0].startswith("AtlasBrowser "):
            return self.authenticate_browser(authorization[0][13:],action)
        subject,jti,parts,_=self._token(authorization)
        return self._principal(subject,jti,parts,action)

    def _prune(self,now):
        self._sessions={k:v for k,v in self._sessions.items() if v[3]>now}
        self._exchanged={k:v for k,v in self._exchanged.items() if v>now}

    def open_browser_session(self,authorization):
        subject,jti,parts,expires=self._token(authorization)
        principal=self._principal(subject,jti,parts,"projects:read")
        with self._lock:
            now=time.monotonic()
            self._prune(now)
            if expires<=time.time() or jti in self._exchanged:raise Unauthenticated()
            if len(self._sessions)>=MAX_BROWSER_SESSIONS or len(self._exchanged)>=MAX_BROWSER_SESSIONS:raise AuthUnavailable()
            handle=secrets.token_urlsafe(32)
            self._sessions[sha256(handle.encode("ascii")).digest()]=(subject,jti,parts,now+BROWSER_LIFETIME,principal)
            self._exchanged[jti]=now+BROWSER_LIFETIME
            return handle

    def authenticate_browser(self,handle,action):
        if type(handle) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{43}",handle):
            raise Unauthenticated()
        with self._lock:
            self._prune(time.monotonic())
            key=sha256(handle.encode("ascii")).digest()
            session=self._sessions.get(key)
            if session is None:raise Unauthenticated()
            subject,jti,parts,_,original=session
            try:
                principal=self._principal(subject,jti,parts,action)
                if principal!=original:raise Unauthenticated()
                return principal
            except Unauthenticated:
                self._sessions.pop(key,None)
                raise

    def close_browser_session(self,handle):
        with self._lock:
            if type(handle) is str and re.fullmatch(r"[A-Za-z0-9_-]{43}",handle):
                self._sessions.pop(sha256(handle.encode("ascii")).digest(),None)
