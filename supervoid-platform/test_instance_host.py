"""Host/Origin isolation for alternate localhost deployments; in-process only."""
import unittest
from fastapi.testclient import TestClient
from container_app import Gate

class Tests(unittest.TestCase):
    def test_custom_host_and_origin_policy(self):
        app=Gate({"index.html":b"local"},lambda:None,host_port=18766)
        self.assertEqual(app.cookie,"atlas_local_session_18766")
        self.assertEqual(Gate({},lambda:None).cookie,"atlas_local_session")
        if True:
            client=TestClient(app,base_url="http://127.0.0.1:18766")
            self.assertEqual(client.get("/").status_code,200)
            self.assertEqual(client.get("/health/ready").status_code,200)
            self.assertEqual(client.get("/",headers={"Host":"127.0.0.1:8766"}).status_code,403)
            self.assertEqual(client.get("/",headers={"Origin":"http://127.0.0.1:8766"}).status_code,403)
            self.assertEqual(client.get("/",headers={"Origin":"http://127.0.0.1:18766"}).status_code,200)
            self.assertEqual(client.get("/",headers={"X-Forwarded-Host":"127.0.0.1:18766"}).status_code,403)
    def test_invalid_port(self):
        for v in (None,True,0,65536,"18766"):
            with self.subTest(v=v),self.assertRaises(ValueError):Gate({},lambda:None,host_port=v)

if __name__=="__main__":unittest.main()
