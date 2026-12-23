import unittest
from fastapi.testclient import TestClient
from container_app import Gate
class Tests(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(Gate({"index.html":b"test","assets/main.js":b"script"},lambda:None),base_url="http://127.0.0.1:8766")
    def test_static(self):
        self.assertEqual(self.c.get("/").content,b"test")
        self.assertEqual(self.c.get("/assets/main.js").content,b"script")
        self.assertIn("connect-src 'self'",self.c.get("/").headers["content-security-policy"])
        self.assertEqual(self.c.get("/assets/unknown.js").status_code,404)
    def test_health(self):
        self.assertFalse(self.c.get("/health/live").json()["execution_authorized"])
        self.assertEqual(self.c.get("/health/ready").json(),{"ready":True,"authentication":"locked","execution_authorized":False})
        self.assertEqual(self.c.get("/health/ready?x=1").status_code,400)
    def test_locked(self):
        self.assertEqual(self.c.get("/api/v1/projects").status_code,503)
        self.assertEqual(self.c.post("/api/v1/projects",json={}).status_code,404)
        self.assertEqual(self.c.post("/__atlas_test/session",json={}).status_code,404)
    def test_boundary(self):
        for hdr in [{"Host":"other.invalid"},{"Origin":"https://other.invalid"},{"Sec-Fetch-Site":"cross-site"},{"X-Forwarded-For":"127.0.0.1"}]:
            self.assertEqual(self.c.get("/",headers=hdr).status_code,403)
    def test_excluded(self):
        for path in ["/docs","/openapi.json","/simple/","/api/v1/sync/reports","/index.html","/package-lock.json"]:
            self.assertEqual(self.c.get(path).status_code,404)
    def test_unready(self):
        def fail():raise RuntimeError()
        c=TestClient(Gate({},fail),base_url="http://127.0.0.1:8766")
        self.assertEqual(c.get("/health/ready").status_code,503)
        self.assertFalse(c.get("/health/ready").json()["ready"])
if __name__=="__main__":unittest.main()
