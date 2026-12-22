"""Host-only CLI signer; never copied to the Docker build context."""
from pathlib import Path
from uuid import uuid4,UUID
import argparse,json,time,sys,os
import jwt,httpx
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization as ser
ISSUER="https://supervoid-engine.local.invalid"
AUD="supervoid-engine-local-portal"
CLIENT="supervoid-engine-cli"
def target_port():
    raw=os.environ.get("ATLAS_LOCAL_PORT","8766")
    need(raw.isascii() and raw.isdecimal() and 1024<=int(raw)<=65535,"invalid local port")
    return int(raw)
def need(ok,label):
    if not ok:raise RuntimeError(label)
def write(p,b):
    with p.open("xb") as f:f.write(b)
def main():
    p=argparse.ArgumentParser();p.add_argument("--private",type=Path,required=True);p.add_argument("mode",choices=("generate","issue","check","revoked"));a=p.parse_args()
    root=a.private;cfg=root/"auth-config.json";keyfile=root/"auth-private.pem";session=root/"auth-session.json"
    if a.mode=="generate":
        need(not cfg.exists() and not keyfile.exists(),"existing identity; preserve")
        key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        pem=key.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo).decode()
        obj={k:str(uuid4()) for k in ("kid","subject","organization_id","user_id")}
        obj["public_key"]=pem
        write(keyfile,key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
        write(cfg,json.dumps(obj,sort_keys=True).encode())
        print("LOCAL IDENTITY AND SIGNER CREATED")
        return
    x=json.loads(cfg.read_text())
    key=ser.load_pem_private_key(keyfile.read_bytes(),password=None)
    need(key.public_key().public_bytes(ser.Encoding.PEM,ser.PublicFormat.SubjectPublicKeyInfo).decode()==x["public_key"],"signer mismatch")
    if a.mode=="issue":
        need(not session.exists(),"previous session must be revoked")
        n=int(time.time());jti=str(uuid4())
        token=jwt.encode({"iss":ISSUER,"aud":AUD,"client_id":CLIENT,"sub":x["subject"],"iat":n,"nbf":n,"exp":n+240,"jti":jti,"scope":"projects:read projects:write"},key,algorithm="RS256",headers={"typ":"at+jwt","kid":x["kid"]})
        with httpx.Client(base_url="http://127.0.0.1:"+str(target_port()),trust_env=False,timeout=8,follow_redirects=False) as c:
            r=c.get("/api/v1/projects",headers={"Authorization":"Bearer "+token})
            need(r.status_code==200,"token or service refused")
        # store session ID, not token. stdout captured by the CLI and shown only in an interactive terminal.
        write(session,json.dumps({"jti":jti,"expires":n+240}).encode())
        print(token)
    elif a.mode=="check":
        with httpx.Client(base_url="http://127.0.0.1:"+str(target_port()),trust_env=False,timeout=8,follow_redirects=False) as c:
            need(c.get("/health/ready").json()=={"ready":True,"authentication":"cli-token","execution_authorized":False},"readiness")
            need(c.get("/api/v1/projects").status_code==401,"anonymous gate")
            need(c.get("/api/v1/projects",headers={"Authorization":"Bearer invalid"}).status_code==401,"forged token")
            need(c.post("/__atlas_test/session",json={}).status_code==404,"temporary test session")
            need(c.post("/api/v1/execute",json={}).status_code==404,"execution")
            need(c.post("/api/v1/projects",json={"name":"refused","request_id":str(uuid4())}).status_code==401,"anonymous write")
        print("LOCAL AUTH HTTP: 6/6 PASS; NO EXECUTION")
    else:
        xsession=json.loads(session.read_text())
        jti=xsession["jti"];need(str(UUID(jti,version=4))==jti,"session ID")
        n=int(time.time())
        probe=jwt.encode({"iss":ISSUER,"aud":AUD,"client_id":CLIENT,"sub":x["subject"],"iat":n,"nbf":n,"exp":n+60,"jti":jti,"scope":"projects:read"},key,algorithm="RS256",headers={"typ":"at+jwt","kid":x["kid"]})
        with httpx.Client(base_url="http://127.0.0.1:"+str(target_port()),trust_env=False,timeout=8) as c:
            need(c.get("/api/v1/projects",headers={"Authorization":"Bearer "+probe}).status_code==401,"revocation refused")
        session.unlink();print("SESSION REVOCATION VERIFIED")
if __name__=="__main__":
    try:main()
    except Exception as e:print("LOCAL AUTH REFUSED:",type(e).__name__,file=sys.stderr);raise SystemExit(2) from None
