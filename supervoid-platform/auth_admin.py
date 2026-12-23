"""Owner-invoked one-shot DB administration, never exposed over HTTP."""
from pathlib import Path
import sys
from database import *
from local_auth import load_config,ISSUER,uid
def main():
    if len(sys.argv) not in (2,3):raise ValueError("usage")
    mode=sys.argv[1]
    x=load_config(Path("/run/secrets/auth_config"))
    e=engine(ADMIN)
    try:
        with e.begin() as c:
            boundary(c,ADMIN);need(tables(c)==TABLES,"schema")
            need(c.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalar_one()==HEAD,"migration head")
            assert_cluster(c)
            c.exec_driver_sql(f"SET LOCAL ROLE {OWNER}")
            if mode=="configure" and len(sys.argv)==2:
                need(not c.exec_driver_sql("SELECT EXISTS(SELECT 1 FROM public.human_identity_binding)").scalar_one(),"identity already configured")
                for n in sorted(WRITE):c.exec_driver_sql(f"GRANT INSERT ON public.{n} TO {RUNTIME}")
                for n in sorted(UPDATE):c.exec_driver_sql(f"GRANT UPDATE (revoked) ON public.{n} TO {RUNTIME}")
                c.execute(sa.text("INSERT INTO public.human_identity_binding(issuer,subject,organization_id,user_id,role,active) VALUES (:issuer,:subject,:organization_id,:user_id,'developer',true)"),{"issuer":ISSUER,**{k:x[k] for k in ("subject","organization_id","user_id")}})
            elif mode=="revoke" and len(sys.argv)==3:
                c.execute(sa.text("INSERT INTO public.human_token_revocation(issuer,token_id) VALUES (:issuer,:jti) ON CONFLICT DO NOTHING"),{"issuer":ISSUER,"jti":uid(sys.argv[2])})
            else:raise ValueError("operation")
        r=engine(RUNTIME)
        try: verify_runtime(r)
        finally: r.dispose()
        print("AUTH ADMIN:",mode,"PASS",flush=True)
    finally:e.dispose()
if __name__=="__main__":
    try:main()
    except Exception as e:print("AUTH ADMIN REFUSED:",type(e).__name__,flush=True);raise SystemExit(2) from None
