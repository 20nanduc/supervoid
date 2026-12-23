import contextlib,io,json,unittest
from unittest.mock import MagicMock,patch
from supervoid_engine_dev.cli import main
from supervoid_engine_dev import portal
from supervoid_engine_dev.platform import Refused
class Tests(unittest.TestCase):
    def cli(self,cmd,fail=False):
        with patch("supervoid_engine_dev.cli.LocalPlatform") as p,patch("supervoid_engine_dev.cli.open_portal") as op,contextlib.redirect_stdout(io.StringIO()) as out,contextlib.redirect_stderr(io.StringIO()):
            p.return_value.port=8766
            if fail:getattr(p.return_value,cmd).side_effect=Refused("failed")
            result=main([cmd])
            return result,out.getvalue(),p.return_value,op
    def test_start(self):
        r,o,p,_=self.cli("start");self.assertEqual(r,0);self.assertIn(portal.PORTAL_URL,o);p.start.assert_called_once()
    def test_login(self):
        r,o,p,_=self.cli("login");self.assertEqual(r,0);self.assertIn(portal.PORTAL_URL,o);p.login.assert_called_once()
    def test_status(self):
        r,o,_,_=self.cli("status");self.assertEqual(r,0);self.assertIn("Configured address",o);self.assertIn(portal.PORTAL_URL,o)
    def test_failed_login_has_no_url(self):
        r,o,_,_=self.cli("login",True);self.assertEqual(r,2);self.assertNotIn(portal.PORTAL_URL,o)
    def test_failed_start_has_no_url(self):
        r,o,_,_=self.cli("start",True);self.assertEqual(r,2);self.assertNotIn(portal.PORTAL_URL,o)
    def test_open_command(self):
        r,_,p,op=self.cli("open");self.assertEqual(r,0);p.status.assert_called_once();op.assert_called_once()
    def responses(self,status=200,ready=True,root_status=200):
        health=MagicMock();health.__enter__.return_value=health;health.status=status
        health.getheader.return_value="application/json"
        health.read.return_value=json.dumps({"ready":ready,"authentication":"cli-token","execution_authorized":False}).encode()
        root=MagicMock();root.__enter__.return_value=root;root.status=root_status;root.getheader.return_value="text/html; charset=utf-8"
        return [health,root]
    def test_probe_fixed_address(self):
        with patch.object(portal.http.client,"HTTPConnection") as c:
            c.return_value.getresponse.side_effect=self.responses()
            portal.check_portal()
            c.assert_called_once_with("127.0.0.1",8766,timeout=3)
            self.assertEqual([a.args[:2] for a in c.return_value.request.call_args_list],[("GET","/health/ready"),("GET","/")])
    def test_probe_refuses_redirect(self):
        with patch.object(portal.http.client,"HTTPConnection") as c:
            c.return_value.getresponse.side_effect=self.responses(status=302)
            with self.assertRaises(Refused):portal.check_portal()
            self.assertEqual(c.return_value.request.call_count,1)
    def test_open_refused_no_browser(self):
        with patch.object(portal,"check_portal",side_effect=Refused("no")),patch.object(portal.webbrowser,"open") as b:
            with self.assertRaises(Refused):portal.open_portal()
            b.assert_not_called()
    def test_open_fixed_url(self):
        with patch.object(portal,"check_portal"),patch.object(portal.webbrowser,"open",return_value=True) as b,contextlib.redirect_stdout(io.StringIO()):
            portal.open_portal()
            b.assert_called_once_with(portal.PORTAL_URL,new=2,autoraise=True)
    def test_unready(self):
        with patch.object(portal.http.client,"HTTPConnection") as c:
            c.return_value.getresponse.side_effect=self.responses(ready=False)
            with self.assertRaises(Refused):portal.check_portal()
    def test_root_refused(self):
        with patch.object(portal.http.client,"HTTPConnection") as c:
            c.return_value.getresponse.side_effect=self.responses(root_status=403)
            with self.assertRaises(Refused):portal.check_portal()
if __name__=="__main__":unittest.main(verbosity=2)
