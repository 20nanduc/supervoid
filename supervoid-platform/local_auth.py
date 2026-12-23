"""Local-only issuer configuration and fixed token profile. No network issuer."""
from pathlib import Path
from uuid import UUID
from supervoid_engine_backend.auth import TokenPolicy,pairs
import json
ISSUER="https://supervoid-engine.local.invalid"
AUD="supervoid-engine-local-portal"
CLIENT="supervoid-engine-cli"
LIFETIME=240
def uid(s):
    if type(s) is not str or str(UUID(s,version=4))!=s:raise ValueError("identity")
    return s
def load_config(path):
    if path.stat().st_size>8192:raise ValueError("config bounds")
    x=json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=pairs)
    if type(x) is not dict or set(x)!={"kid","subject","organization_id","user_id","public_key"}:raise ValueError("config shape")
    for k in ("kid","subject","organization_id","user_id"):uid(x[k])
    policy_for(x)
    return x
def policy_for(x):
    return TokenPolicy(ISSUER,AUD,CLIENT,{x["kid"]:x["public_key"].encode("ascii")},LIFETIME)
