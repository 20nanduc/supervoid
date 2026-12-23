"""Fixed local URL; no token access, proxy, redirects or remote transport."""
import http.client,json,webbrowser
from .platform import Refused
PORTAL_URL="http://127.0.0.1:8766/"

def check_portal(port=8766):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        conn.request("GET","/health/ready",headers={"Accept":"application/json"})
        with conn.getresponse() as response:
            data=response.read(4097)
            if response.status!=200 or len(data)>4096 or response.getheader("Content-Type","").split(";")[0]!="application/json":
                raise Refused("portal readiness refused")
            result=json.loads(data)
            if result!={"ready":True,"authentication":"cli-token","execution_authorized":False}:
                raise Refused("unexpected portal readiness")
        conn.close()
        conn.request("GET","/",headers={"Accept":"text/html"})
        with conn.getresponse() as response:
            if response.status!=200 or response.getheader("Content-Type","").split(";")[0]!="text/html":
                raise Refused("portal entry refused; open exact address in a new tab")
    except (OSError,http.client.HTTPException,ValueError) as e:
        raise Refused("local portal unavailable or invalid response") from None
    finally:
        conn.close()

def show_url(port=8766):
    print("Portal URL: http://127.0.0.1:"+str(port)+"/",flush=True)

def open_portal(port=8766):
    check_portal(port)
    show_url(port)
    if not webbrowser.open("http://127.0.0.1:"+str(port)+"/",new=2,autoraise=True):
        raise Refused("browser launch failed; copy the portal URL manually")
    print("Browser launch requested; browser acceptance is manual.",flush=True)
