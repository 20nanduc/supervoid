import base64
from dataclasses import replace
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urljoin
from zipfile import ZipFile
import csv
import unittest
from fastapi.testclient import TestClient
from supervoid_engine_backend.registry import (
    Catalogue, Grant, DistributionAccess, build_registry_app, canonical, digest,
)

NAME="atlas-fixture-demo"
OTHER="atlas-fixture-other"
CID="1"*32
SECRET="a"*64
NOW=1000

def wheel(name, version="1.0.0"):
    # Inert, metadata-only wheel with a valid RECORD; no executable code.
    stem=name.replace("-","_")+"-"+version
    d=stem+".dist-info/"
    payload={
        d+"METADATA":f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\n".encode(),
        d+"WHEEL":b"Wheel-Version: 1.0\nGenerator: atlas-fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    import hashlib,io
    s=io.StringIO(newline="")
    w=csv.writer(s,lineterminator="\n")
    for k,b in payload.items():
        w.writerow((k,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("="),len(b)))
    w.writerow((d+"RECORD","",""))
    payload[d+"RECORD"]=s.getvalue().encode()
    buf=BytesIO()
    with ZipFile(buf,"w") as z:
        for k,b in payload.items(): z.writestr(k,b)
    f=stem+"-py3-none-any.whl"
    b=buf.getvalue()
    return {"name":name,"version":version,"filename":f,"size":len(b),"sha256":digest(b)},b

def fixture():
    records=[];blobs={}
    for name,version in ((NAME,"1.0.0"),(NAME,"1.1.0"),(OTHER,"1.0.0")):
        r,b=wheel(name,version);records.append(r);blobs[r["filename"]]=b
    return {"schema":1,"mode":"synthetic-only","releases":records},blobs

def header(cid=CID,secret=SECRET):
    return {"Authorization":"Basic "+base64.b64encode(f"{cid}:{secret}".encode()).decode()}

class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[]
    def handle_starttag(self, tag, attrs):
        if tag=="a": self.links.append(dict(attrs)["href"])

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.m,self.blobs=fixture()
        self.raw=canonical(self.m)
        self.cat=Catalogue.load(self.raw,digest(self.raw),self.blobs)
        self.g=Grant(CID,digest(SECRET.encode()),frozenset({NAME}),NOW+10)
        self.receipts=[]
        self.client=TestClient(build_registry_app(catalogue=self.cat,
            access=DistributionAccess(lambda cid:self.g if cid==CID else None,self.audit,lambda:NOW)))
        self.addCleanup(self.client.close)
        self.r=self.m["releases"][0]
        self.path="/files/"+self.r["filename"]
        self.headers=header()

    def audit(self,receipt):
        self.receipts.append(receipt);return True

    def get(self,path,**kw):
        return self.client.get(path,headers=self.headers,**kw)

    def test_locked(self):
        with TestClient(build_registry_app()) as c:
            for path in ("/simple/","/simple/"+NAME+"/",self.path):
                self.assertEqual(c.get(path,headers=self.headers).status_code,503)
            self.assertFalse(c.get("/health/live").json()["release_authorized"])
        with self.assertRaises(ValueError): build_registry_app(catalogue=self.cat)

    def test_root_filtered(self):
        r=self.get("/simple/");self.assertEqual(r.status_code,200)
        self.assertIn(NAME,r.text);self.assertNotIn(OTHER,r.text)
        self.assertEqual(r.headers["cache-control"],"no-store")

    def test_all_versions_and_exact_hashes(self):
        r=self.get("/simple/"+NAME+"/")
        p=Links();p.feed(r.text)
        self.assertEqual(len(p.links),2)
        for href in p.links:
            url,frag=urljoin("/simple/"+NAME+"/",href).split("#")
            out=self.get(url)
            self.assertEqual(out.status_code,200)
            self.assertEqual(frag,"sha256="+digest(out.content))
            self.assertEqual(out.content,self.blobs[url.split("/")[-1]])
        self.assertEqual(len(self.receipts),2)

    def test_exact_download_receipt(self):
        r=self.get(self.path);self.assertEqual(r.content,self.blobs[self.r["filename"]])
        self.assertEqual(r.headers["content-type"],"application/octet-stream")
        rec=self.receipts[0]
        self.assertEqual((rec.credential_id,rec.name,rec.filename,rec.sha256,rec.manifest_digest,rec.authorized_at),
                         (CID,NAME,self.r["filename"],self.r["sha256"],digest(self.raw),NOW))
        self.assertNotIn(SECRET,repr(rec))

    def test_missing_credentials(self):
        for path in ("/simple/",self.path):
            r=self.client.get(path);self.assertEqual(r.status_code,401);self.assertIn("Basic",r.headers["www-authenticate"])
        self.assertFalse(self.receipts)

    def test_wrong_secret_or_id(self):
        for h in (header(secret="b"*64),header(cid="2"*32)):
            self.assertEqual(self.client.get(self.path,headers=h).status_code,401)
        self.assertFalse(self.receipts)

    def test_human_bearer_not_distribution(self):
        self.assertEqual(self.client.get(self.path,headers={"Authorization":"Bearer sample"}).status_code,401)

    def test_duplicate_malformed_and_oversized_headers(self):
        for h in ([("Authorization",self.headers["Authorization"])]*2,
                  {"Authorization":"Basic !!!"},{"Authorization":"Basic "+"x"*181}):
            self.assertEqual(self.client.get(self.path,headers=h).status_code,401)

    def test_expired_revoked(self):
        for g in (replace(self.g,expires_at=NOW),replace(self.g,enabled=False)):
            self.g=g;self.assertEqual(self.get(self.path).status_code,401)
        self.assertFalse(self.receipts)

    def test_revocation_after_index(self):
        self.assertEqual(self.get("/simple/"+NAME+"/").status_code,200)
        self.g=replace(self.g,enabled=False)
        self.assertEqual(self.get(self.path).status_code,401)

    def test_cross_entitlement_and_missing_same(self):
        foreign=self.get("/simple/"+OTHER+"/")
        missing=self.get("/simple/atlas-fixture-unknown/")
        self.assertEqual((foreign.status_code,missing.status_code),(404,404))
        self.assertEqual(foreign.content,missing.content)
        foreign=self.get("/files/"+self.m["releases"][-1]["filename"])
        missing=self.get("/files/missing.whl")
        self.assertEqual((foreign.status_code,missing.status_code),(404,404))
        self.assertEqual(foreign.content,missing.content)
        self.assertFalse(self.receipts)

    def test_directory_fault(self):
        def fail(_): raise OSError("private")
        with TestClient(build_registry_app(catalogue=self.cat,access=DistributionAccess(fail,self.audit))) as c:
            r=c.get(self.path,headers=self.headers)
            self.assertEqual(r.status_code,503);self.assertNotIn("private",r.text)

    def test_directory_invalid_grant(self):
        self.g=replace(self.g,packages={NAME})
        self.assertEqual(self.get(self.path).status_code,503)

    def test_audit_failure(self):
        def fail(_): raise OSError()
        for sink in (lambda _:False,lambda _:None,fail):
            with TestClient(build_registry_app(catalogue=self.cat,access=DistributionAccess(lambda _:self.g,sink,lambda:NOW))) as c:
                self.assertEqual(c.get(self.path,headers=self.headers).status_code,503)

    def test_no_upload_or_execution(self):
        for route in ("/simple/","/upload","/execute","/api/v1/projects",self.path):
            self.assertIn(self.client.post(route).status_code,(404,405))
        self.assertFalse(self.receipts)

    def test_query_no_redirect_or_noncanonical(self):
        self.assertEqual(self.get(self.path+"?token=secret").status_code,400)
        for route in ("/simple/"+NAME,"/simple/ATLAS_FIXTURE_DEMO/","/files/unknown","/files/%2e%2e%2fother"):
            self.assertEqual(self.get(route,follow_redirects=False).status_code,404)
        self.assertFalse(self.receipts)

    def test_manifest_wrong_pin_or_extra(self):
        with self.assertRaises(ValueError): Catalogue.load(self.raw,"0"*64,self.blobs)
        with self.assertRaises(ValueError): Catalogue.load(self.raw,digest(self.raw),self.blobs|{"extra":b"x"})

    def test_artifact_tamper(self):
        f=self.r["filename"];wrong=self.blobs|{f:b"x"*len(self.blobs[f])}
        with self.assertRaises(ValueError): Catalogue.load(self.raw,digest(self.raw),wrong)

    def test_manifest_duplicate_or_noncanonical(self):
        for raw in (self.raw.replace(b'"schema":1',b'"schema":1,"schema":1'), self.raw+b"\n"):
            with self.assertRaises(ValueError): Catalogue.load(raw,digest(raw),self.blobs)
        self.m["releases"].append(self.r)
        raw=canonical(self.m)
        with self.assertRaises(ValueError): Catalogue.load(raw,digest(raw),self.blobs)

    def test_no_proprietary_or_path_artifact(self):
        for changes in ({"name":"supervoid-engine"},{"filename":"../evil.whl"},{"version":"bad"},{"size":True}):
            m,b=fixture();m["releases"][0].update(changes)
            raw=canonical(m)
            with self.assertRaises(ValueError): Catalogue.load(raw,digest(raw),b)

    def test_immutable_snapshot(self):
        self.blobs.clear();self.m["releases"].clear()
        self.assertEqual(self.get(self.path).status_code,200)
        with self.assertRaises(TypeError): self.cat._by_file["new"]="bad"

    def test_no_scope_expansion_headers(self):
        r=self.client.get("/simple/"+OTHER+"/",headers=self.headers|{"X-Organization-ID":"admin","X-Scope":"*"})
        self.assertEqual(r.status_code,404)
