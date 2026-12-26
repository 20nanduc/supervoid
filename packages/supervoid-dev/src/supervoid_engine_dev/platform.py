"""Local Docker lifecycle. No assessment execution or remote transport."""
from contextlib import contextmanager
from pathlib import Path
from hashlib import sha256
from importlib.metadata import version
import base64, json, os, re, secrets, shutil, socket, stat, subprocess, sys
from uuid import UUID
from . import build_profile as foundation_profile

PINS={"supervoid-engine":"1.0.0","supervoid-engine-ske":"0.1.1","supervoid-engine-adv-001":"0.1.1","supervoid-engine-integration":"0.1.2","supervoid-engine-admission":"0.1.2","supervoid-engine-offline":"0.1.4","supervoid-engine-dev":"0.1.18"}
PROJECT="supervoid-engine-integrated-local"
IMAGE="supervoid-engine-local:fix06-0.1.9"
COMPOSE=Path(__file__).with_name("compose.yaml")
INSTANCE_PATTERN=re.compile(r"[a-z][a-z0-9-]{2,35}\Z")
def instance_contract(instance=None,port=None):
    """No implicit fallback from a named instance to the existing local deployment."""
    if instance is None:
        need(port is None,"portal port requires an explicit instance")
        return PROJECT,8766,IMAGE,"ATLAS-ENGINE-INTEGRATED-V1"
    need(type(instance) is str and INSTANCE_PATTERN.fullmatch(instance) is not None and not instance.endswith("-"),"invalid instance identifier")
    need(type(port) is int and 1024<=port<=65535 and port!=8766,"explicit non-default loopback port required")
    need("supervoid-engine-"+instance!=PROJECT,"existing project identifier reserved")
    return "supervoid-engine-"+instance,port,"supervoid-engine-local:instance-"+instance+"-0.1.18","ATLAS-ENGINE-INSTANCE-"+instance

def instance_compose(project,port,image):
    original=COMPOSE.read_text(encoding="utf-8")
    if project==PROJECT and port==8766 and image==IMAGE:return original.encode("utf-8")
    need(original.count("name: "+PROJECT)==1 and original.count("127.0.0.1:8766:8766")==1 and original.count("image: "+IMAGE)==3,"compose template drift")
    altered=original.replace("name: "+PROJECT,"name: "+project,1).replace("127.0.0.1:8766:8766","127.0.0.1:"+str(port)+":8766",1).replace("image: "+IMAGE,"image: "+image)
    needle="  portal:\n    image: "+image+"\n"
    need(altered.count(needle)==1,"portal environment anchor mismatch")
    altered=altered.replace(needle,needle+"    environment:\n      ATLAS_PUBLIC_PORT: \""+str(port)+"\"\n",1)
    # Internal health probe uses container port 8766, but must supply the external
    # allowlisted Host value. Do not relax the strict request gate.
    old_probe="urllib.request.urlopen('http://127.0.0.1:8766/health/ready',timeout=5)"
    new_probe=("urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8766/health/ready',"
               "headers={'Host':'127.0.0.1:"+str(port)+"'}),timeout=5)")
    need(altered.count(old_probe)==1,"healthcheck template drift")
    altered=altered.replace(old_probe,new_probe,1)
    return altered.encode("utf-8")
class Refused(RuntimeError): pass
def need(ok, label):
    if not ok: raise Refused(label)
def versions():
    got={n:version(n) for n in PINS}
    need(got==PINS,"installed package version mismatch")
    return got
def checked(path,kind):
    p=Path(path).absolute()
    for x in (p,*p.parents):
        s=x.lstat()
        need(not stat.S_ISLNK(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400,"linked path refused")
        need(stat.S_ISREG(s.st_mode) if x==p and kind=="file" else stat.S_ISDIR(s.st_mode),"path type")
    return p
def digest(p): return sha256(p.read_bytes()).hexdigest()
def write(p,b):
    with p.open("xb") as f: f.write(b)
def read(p): return json.loads(checked(p,"file").read_text(encoding="utf-8"))
def verify_build_profile(out):
    out=checked(out,"dir"); r=read(out/"build-receipt.json"); ctx=checked(out/"context","dir")
    need(r.get("host_gate_mode")=="loopback-instance-v1" and r.get("execution_authorized") is False,"build receipt")
    if "build_profile" not in r:
        # Preserve the original verified 0.1.17 receipt profile exactly.
        need(r["frontend_tests"]==55 and r["backend_sources"]==44 and len(r["backend"])==44,"legacy build receipt")
        backend_test_count=124
    else:
        need(r.get("build_profile")==foundation_profile.PROFILE_ID,"unknown build profile")
        need(type(r.get("frontend_tests")) is int and r["frontend_tests"]==foundation_profile.FRONTEND_TEST_COUNT
             and type(r.get("backend_tests")) is int and r["backend_tests"]==foundation_profile.BACKEND_TEST_COUNT
             and type(r.get("backend_sources")) is int and r["backend_sources"]==len(foundation_profile.BACKEND_FILES)
             and r.get("frontend_test_files")==list(foundation_profile.FRONTEND_TEST_FILES)
             and type(r.get("frontend")) is dict
             and {n for n in r["frontend"] if n.startswith("tests/") and n.endswith(".test.mjs")}==
                 {"tests/"+n for n in foundation_profile.FRONTEND_TEST_FILES}
             and type(r.get("backend")) is dict
             and set(r["backend"])==set(foundation_profile.BACKEND_FILES),"foundation build receipt")
        backend_test_count=foundation_profile.BACKEND_TEST_COUNT
    need(0<len(r["assets"])<=100,"build inventory bounds")
    expected={**{"backend/"+n:h for n,h in r["backend"].items()},**{"dist/"+n:h for n,h in r["assets"].items()},**r["platform"],**r["wheels"]}
    need(set(r["wheels"])=={"offline-requirements.txt"}|{"wheelhouse/"+n.replace("-","_")+"-"+PINS[n]+"-py3-none-any.whl" for n in ("supervoid-engine","supervoid-engine-ske","supervoid-engine-adv-001","supervoid-engine-offline")},"wheel receipt")
    files={}
    for p in ctx.rglob("*"):
        if p.is_dir(): checked(p,"dir")
        else: checked(p,"file"); files[p.relative_to(ctx).as_posix()]=digest(p)
    need(set(files)==set(expected)|{"assets.json"},"unexpected build files")
    need(all(files[n]==h for n,h in expected.items()),"build drift")
    need(read(ctx/"assets.json")==r["assets"],"asset manifest")
    need((ctx/"compose.yaml").read_bytes()==COMPOSE.read_bytes(),"canonical compose mismatch")
    return ctx,backend_test_count
def verify_build(out):
    return verify_build_profile(out)[0]
def clean_env():
    env=os.environ.copy()
    for n in env:
        need(not re.match(r"^(DOCKER_HOST|DOCKER_CONTEXT|DOCKER_CONFIG|DOCKER_TLS_VERIFY|DOCKER_CERT_PATH|COMPOSE_.*|ATLAS_LOCAL_SECRET_DIR|ATLAS_EXPECTED_CLUSTER|ATLAS_LOCAL_PORT|ATLAS_PUBLIC_PORT)$",n,re.I),"environment override")
    for n in ("PYTHONPATH","PYTHONHOME"):env.pop(n,None)
    return env
class LocalPlatform:
    def __init__(self,adk=None,build_context=None,instance=None,portal_port=None):
        self.project,self.port,self.image,self.private_name=instance_contract(instance,portal_port)
        self.compose_bytes=instance_compose(self.project,self.port,self.image)
        self.adk=Path(adk).absolute() if adk else None
        self.build_context=build_context
    def _setup(self):
        versions(); need(os.name=="nt","Windows local candidate only")
        self.env=clean_env()
        self.private=Path(self.env["LOCALAPPDATA"])/self.private_name
        checked(self.private.parent,"dir")
        docker=shutil.which("docker.exe"); need(bool(docker),"Docker CLI unavailable")
        self.docker=checked(docker,"file")
        self.env["ATLAS_LOCAL_SECRET_DIR"]=str(self.private)
        self.env["ATLAS_LOCAL_PORT"]=str(self.port)
        need(self._d("context","inspect","desktop-linux","--format","{{.Endpoints.docker.Host}}",capture=True).strip()=="npipe:////./pipe/dockerDesktopLinuxEngine","unexpected Docker endpoint")
        need(self._d("info","--format","{{.OSType}}/{{.Architecture}}",capture=True).strip() in ("linux/x86_64","linux/amd64"),"Linux amd64 engine required")
        self._acl_preflight()
    def _run(self,args,capture=False,input=None):
        r=subprocess.run([str(x) for x in args],env=self.env,check=False,text=True,
                         stdout=subprocess.PIPE if capture else None,input=input)
        need(r.returncode==0,"local operation failed; preserve state")
        return r.stdout if capture else ""
    def _d(self,*args,capture=False):
        return self._run([self.docker,"--context","desktop-linux",*args],capture=capture)
    def _c(self,*args,capture=False):
        return self._d("compose","--project-name",self.project,"--project-directory",self.private,
                       "--env-file",self.private/"empty.env","--file",self.private/"compose.yaml",*args,capture=capture)
    def _acl_preflight(self):
        result=self._powershell("Get-Acl -LiteralPath $env:LOCALAPPDATA | Out-Null; Write-Output 'ATLAS_ACL_PREFLIGHT_OK'")
        need(result.strip()=="ATLAS_ACL_PREFLIGHT_OK","Windows ACL capability probe failed")
    def _powershell(self,script,input=None):
        path=Path(self.env.get("SystemRoot",r"C:\Windows"))/"System32/WindowsPowerShell/v1.0/powershell.exe"
        # Do not inherit PowerShell 7/user module paths into Windows PowerShell 5.1.
        env=self.env.copy()
        env["PSModulePath"]=str(path.parent/"Modules")
        module="Microsoft.PowerShell.Security" if input is None else "Microsoft.PowerShell.Management"
        preamble="$ErrorActionPreference='Stop';$env:PSModulePath=$PSHOME+'\\Modules';Import-Module "+module+" -ErrorAction Stop;\n"
        encoded=base64.b64encode((preamble+script).encode("utf-16-le")).decode("ascii")
        r=subprocess.run([str(checked(path,"file")),"-NoLogo","-NoProfile","-NonInteractive","-EncodedCommand",encoded],
                         env=env,check=False,text=True,stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE,input=input)
        if r.returncode:
            # ACL scripts contain no credentials. Clipboard input must never be reported.
            detail=(r.stderr or r.stdout or "").strip()[:600] if input is None else ""
            raise Refused("Windows "+("ACL" if input is None else "clipboard")+" operation failed (exit "+str(r.returncode)+")"+(": "+detail if detail else ""))
        return r.stdout
    def _empty_private(self):
        checked(self.private,"dir")
        need(not any(self.private.iterdir()),"local state is not empty; preserve")
    def _acl(self,create=False):
        if create:
            checked(self.private.parent,"dir")
            if self.private.exists(): self._empty_private()
            else: self.private.mkdir()
        checked(self.private,"dir")
        for p in self.private.iterdir():checked(p,"file")
        create_script="""
$acl=Get-Acl -LiteralPath $p
if($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ne $sid){throw 'unexpected private owner'}
$acl.SetAccessRuleProtection($true,$false)
foreach($r in @($acl.Access)){[void]$acl.RemoveAccessRuleSpecific($r)}
$inherit=[System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
foreach($id in @($sid,'S-1-5-18')){
 $identity=[System.Security.Principal.SecurityIdentifier]::new($id)
 $rule=[System.Security.AccessControl.FileSystemAccessRule]::new($identity,[System.Security.AccessControl.FileSystemRights]::FullControl,$inherit,[System.Security.AccessControl.PropagationFlags]::None,[System.Security.AccessControl.AccessControlType]::Allow)
 $acl.AddAccessRule($rule)
}
Set-Acl -LiteralPath $p -AclObject $acl
"""
        check_script="""
$items=@(Get-Item -LiteralPath $p -Force)
$items+=@(Get-ChildItem -LiteralPath $p -Force)
foreach($item in $items){
 if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'linked private path'}
 $acl=Get-Acl -LiteralPath $item.FullName
 if($item.FullName -eq $p -and -not $acl.AreAccessRulesProtected){throw 'unprotected private directory'}
 $allowed=@()
 foreach($r in $acl.Access){
  $id=$r.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
  if($id -notin @($sid,'S-1-5-18') -or $r.AccessControlType -ne [System.Security.AccessControl.AccessControlType]::Allow){throw 'unexpected private ACL'}
  if(($r.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::FullControl) -eq [System.Security.AccessControl.FileSystemRights]::FullControl){$allowed+=$id}
 }
 if($sid -notin $allowed -or 'S-1-5-18' -notin $allowed){throw 'required private ACL missing'}
}
"""
        self._powershell("$ErrorActionPreference='Stop';$p=$env:ATLAS_LOCAL_SECRET_DIR;$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;"+(create_script if create else "")+check_script)
    @contextmanager
    def _lock(self):
        self._acl()
        lock=self.private/"operation.lock"
        write(lock,b"busy")
        try: yield
        finally: lock.unlink()
    def _host(self,mode,capture=False):
        return self._run([sys.executable,"-I","-B","-m","supervoid_engine_dev.host_auth","--private",self.private,mode],capture=capture)
    def _image(self):
        value=self._d("image","inspect","--format","{{.Id}}",self.image,capture=True).strip()
        need(re.fullmatch(r"sha256:[0-9a-f]{64}",value) is not None,"image identity")
        return value
    def _container(self,service):
        id=self._c("ps","-q",service,capture=True).strip()
        need(re.fullmatch("[0-9a-f]{12,64}",id) is not None,"missing or ambiguous container")
        row=json.loads(self._d("inspect",id,capture=True))[0]
        need(row["Config"]["Labels"].get("com.docker.compose.project")==self.project and row["Config"]["Labels"].get("com.docker.compose.service")==service,"container project identity")
        need(row["State"]["Running"],"container stopped")
        return id,row
    def _cluster(self):
        id,row=self._container("db")
        need(not row["HostConfig"].get("PortBindings"),"database port published")
        ds=[m for m in row["Mounts"] if m["Destination"]=="/var/lib/postgresql/data"]
        need(len(ds)==1 and ds[0]["Type"]=="volume" and ds[0]["Name"]==self.project+"_data","database volume")
        raw=self._d("exec","--user","postgres",id,"pg_controldata","/var/lib/postgresql/data",capture=True)
        m=re.search(r"(?m)^Database system identifier:\s+([0-9]{19,20})\s*$",raw)
        need(m is not None,"database cluster identity missing")
        return m.group(1)
    def _portal(self,r):
        need(self._cluster()==r["cluster"],"cluster changed")
        _,p=self._container("portal"); h=p["HostConfig"]
        need(p["Image"]==r["image"] and p["Config"]["User"]=="10001:10001","portal image/user")
        need(not h["Privileged"] and h["ReadonlyRootfs"] and "ALL" in h["CapDrop"] and any(x in h["SecurityOpt"] for x in ("no-new-privileges:true","no-new-privileges")),"portal boundary")
        need(h["PortBindings"]=={"8766/tcp":[{"HostIp":"127.0.0.1","HostPort":str(self.port)}]},"portal binding")
        need({m["Destination"] for m in p["Mounts"]}=={"/run/secrets/runtime","/run/secrets/auth_config"},"portal secret mounts")
    def _receipt(self):
        r=read(self.private/"initialized.json")
        need(r.get("project")==self.project and (r.get("port",8766)==self.port) and r.get("execution_authorized") is False and re.fullmatch("[0-9]{19,20}",r.get("cluster","")) is not None,"receipt")
        need((self.private/"compose.yaml").read_bytes()==self.compose_bytes and (self.private/"empty.env").read_bytes()==b"","compose drift")
        need(r["image"]==self._image(),"image drift")
        return r
    def _port_free(self):
        with socket.socket() as s: need(s.connect_ex(("127.0.0.1",self.port))!=0,"portal port occupied")
    def _admin(self,mode,cluster,*args):
        self._c("--profile","authsetup","run","--rm","--no-deps","--pull","never","-e","ATLAS_EXPECTED_CLUSTER="+cluster,"auth-admin","python","-B","auth_admin.py",mode,*args)
    def init(self):
        self._setup()
        need(self.build_context is not None,"init requires --build-context R3B build output")
        ctx,backend_test_count=verify_build_profile(self.build_context)
        if self.private.exists():self._empty_private()
        self._port_free()
        need(not self._d("ps","-aq","--filter","label=com.docker.compose.project="+self.project,capture=True).strip(),"project containers already exist")
        need(self.project+"_data" not in self._d("volume","ls","--format","{{.Name}}",capture=True).splitlines(),"database volume already exists")
        need(not self._d("network","ls","-q","--filter","label=com.docker.compose.project="+self.project,capture=True).strip(),"project network exists")
        if self.project!=PROJECT:
            tags=self._d("image","ls","--format","{{.Repository}}:{{.Tag}}",capture=True).splitlines()
            need(self.image not in tags,"instance image tag already exists; preserve")
        self._acl(create=True)
        with self._lock():
            write(self.private/"compose.yaml",self.compose_bytes);write(self.private/"empty.env",b"")
            for n in ("admin","runtime"):write(self.private/(n+".secret"),secrets.token_hex(32).encode("ascii"))
            self._host("generate");self._acl()
            self._d("build","--tag",self.image,str(ctx))
            image=self._image()
            run=["run","--rm","--pull","never","--network","none","--read-only","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777","--cap-drop","ALL","--security-opt","no-new-privileges",self.image]
            self._d(*run,"python","-B","-c","import unittest; r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('/app/backend/tests')); assert r.wasSuccessful() and r.testsRun=="+str(backend_test_count)+" and not r.skipped")
            self._d(*run,"python","-B","/app/test_auth_transport.py")
            self._d(*run,"python","-B","/app/test_instance_host.py")
            self._c("config","--quiet")
            self._c("up","-d","--wait","--wait-timeout","90","--pull","never","db")
            cluster=self._cluster()
            self._c("--profile","setup","run","--rm","--no-deps","--pull","never","-e","ATLAS_EXPECTED_CLUSTER="+cluster,"init")
            self._admin("configure",cluster)
            r={"project":self.project,"port":self.port,"image":image,"cluster":cluster,"execution_authorized":False}
            write(self.private/"initialized.json",json.dumps(r,sort_keys=True).encode())
            print("LOCAL PLATFORM INITIALIZED; PORTAL NOT STARTED; NEW VOLUME")
    def start(self):
        self._setup()
        with self._lock():
            r=self._receipt()
            if not self._c("ps","-q","portal",capture=True).strip():self._port_free()
            self._c("up","-d","--wait","--wait-timeout","90","--pull","never","db")
            need(self._cluster()==r["cluster"],"cluster changed")
            try:
                self._c("up","-d","--wait","--wait-timeout","90","--no-deps","--pull","never","portal");self._portal(r);self._host("check")
            except Exception:
                self._c("stop","portal");raise
    def stop(self):
        self._setup()
        with self._lock():
            self._receipt();self._c("stop","portal","db");print("STOPPED; VOLUME PRESERVED")
    def status(self):
        self._setup()
        with self._lock():
            r=self._receipt()
            if self._c("ps","-q","portal",capture=True).strip():self._portal(r)
            self._c("ps","-a")
    def configure(self):
        self._setup()
        with self._lock():
            self._receipt();print("LOCAL IDENTITY ALREADY CONFIGURED DURING INIT")
    def _revoke(self,r):
        p=self.private/"auth-session.json"
        if p.exists():
            j=read(p)["jti"];need(str(UUID(j,version=4))==j,"invalid session identity")
            self._admin("revoke",r["cluster"],j);self._host("revoked")
    def login(self):
        need(sys.stdout.isatty(),"login requires an interactive private terminal; do not redirect credentials")
        self._setup()
        with self._lock():
            r=self._receipt();self._portal(r);self._revoke(r)
            token=self._host("issue",capture=True).strip()
            need(re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",token) is not None,"invalid local token")
            print("LOGIN TOKEN (expires in four minutes; do not share or record):")
            print(token,flush=True)
    def logout(self):
        self._setup()
        with self._lock():
            r=self._receipt();self._portal(r);self._revoke(r);print("CLI LOGOUT COMPLETE")
    def qualify_fixtures(self):
        need(self.adk is not None,"use --adk pointing to clean source for offline fixture tests")
        root=checked(self.adk,"dir")
        versions()
        p=checked(root/"tools/qualify_offline.py","file")
        subprocess.run([sys.executable,"-I","-B",str(p)],check=True)
