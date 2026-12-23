"""Offline-only governance model. No native dispatch interface."""
import hashlib, json, sqlite3, unicodedata, uuid, threading
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path

class Refused(ValueError): pass

def require(ok, reason):
    if not ok: raise Refused(reason)

def canonical(obj):
    count=0
    def walk(x,d=0):
        nonlocal count
        count+=1; require(d<=32 and count<=100000,'LIMIT')
        if type(x) is str:
            require(unicodedata.normalize('NFC',x)==x and not any(0xD800<=ord(c)<=0xDFFF for c in x),'STRING')
        elif type(x) is int: require(abs(x)<=2**53-1,'INTEGER')
        elif x is None or type(x) is bool: pass
        elif type(x) is list:
            for y in x: walk(y,d+1)
        elif type(x) is dict:
            for k,v in x.items(): require(type(k) is str,'KEY'); walk(k,d+1); walk(v,d+1)
        else: raise Refused('TYPE')
    walk(obj); b=json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode(); require(len(b)<=2097152,'SIZE'); return b

def digest(obj): return hashlib.sha256(canonical(obj)).hexdigest()
def parse(raw):
    require(type(raw) is bytes and len(raw)<=2097152,'SIZE')
    def pairs(p):
        r={}
        for k,v in p: require(k not in r,'DUPLICATE'); r[k]=v
        return r
    try: obj=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs); canonical(obj); return obj
    except (UnicodeError,ValueError,RecursionError) as e: raise Refused('JSON') from e

def shape(o,keys): require(type(o) is dict and set(o)==set(keys.split()),'SHAPE')
def uid(s):
    require(type(s) is str,'UUID')
    try: u=uuid.UUID(s)
    except ValueError as e: raise Refused('UUID') from e
    require(u.version==4 and str(u)==s,'UUID')
def sha(s): require(type(s) is str and len(s)==64 and all(c in '0123456789abcdef' for c in s),'DIGEST')
def stamp(s):
    require(type(s) is str,'TIME')
    try: t=datetime.strptime(s,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError as e: raise Refused('TIME') from e
    require(t.strftime('%Y-%m-%dT%H:%M:%SZ')==s,'TIME'); return int(t.timestamp())

class Anchor:
    """Independent, caller-retained *in-memory* fixture anchor, not a production trust store."""
    def __init__(self):
        self.lock = threading.RLock()
        self.pin = None

class Ledger:
    """Single trusted fixture process. No native dispatch, no automatic recovery."""
    def __init__(self,path,*,anchor,create=False):
        require(type(anchor) is Anchor,'ANCHOR_REQUIRED')
        self.anchor=anchor
        p=Path(path).absolute()
        with anchor.lock:
            require(p.parent.is_dir() and not p.is_symlink(),'STORE')
            if create:
                require(anchor.pin is None,'ANCHOR_ALREADY_BOUND')
                with p.open('xb'): pass
            else:
                require(anchor.pin is not None,'ANCHOR_UNBOUND')
            require(p.is_file(),'STORE')
            self.db=sqlite3.connect(p.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=5)
            try:
                self.db.execute('PRAGMA synchronous=FULL')
                if create:
                    self.db.executescript("""CREATE TABLE identity(id TEXT PRIMARY KEY);
                    CREATE TABLE runs(nonce TEXT PRIMARY KEY, root TEXT NOT NULL, request TEXT NOT NULL, approval TEXT NOT NULL, expires INTEGER NOT NULL, generation INTEGER NOT NULL, state TEXT NOT NULL, reservations INTEGER NOT NULL DEFAULT 0, last_time INTEGER NOT NULL);
                    CREATE UNIQUE INDEX active_root ON runs(root) WHERE state IN ('reserved','baseline','scenario','quarantined');
                    CREATE TABLE events(seq INTEGER PRIMARY KEY, nonce TEXT NOT NULL, payload BLOB NOT NULL, digest TEXT NOT NULL);
                    CREATE TABLE authority(id INTEGER PRIMARY KEY CHECK(id=1), generation INTEGER NOT NULL, pin TEXT NOT NULL, last_time INTEGER NOT NULL);""")
                    self.db.execute('INSERT INTO identity VALUES(?)',(str(uuid.uuid4()),))
                    anchor.pin=self._snapshot()
                require(self.db.execute('PRAGMA integrity_check').fetchone()==('ok',),'STORE')
                with self.tx(): pass
            except BaseException:
                self.db.close()
                raise
    def close(self): self.db.close()
    def _snapshot(self):
        # Bind logical content, schema, order, count and event bytes. Streaming hash
        # avoids an aggregate record-size ceiling. This is not physical file identity.
        h=hashlib.sha256()
        for query in (
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name",
            "SELECT * FROM identity ORDER BY id",
            "SELECT * FROM runs ORDER BY nonce",
            "SELECT seq,nonce,hex(payload),digest FROM events ORDER BY seq",
            "SELECT * FROM authority ORDER BY id"):
            h.update(canonical(query)+b'\n')
            for row in self.db.execute(query):
                h.update(canonical(list(row))+b'\n')
        return h.hexdigest()
    @contextmanager
    def tx(self):
        with self.anchor.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                require(self._snapshot()==self.anchor.pin,'ANCHOR_MISMATCH')
                yield
                pin=self._snapshot()
                self.db.execute('COMMIT')
            except BaseException:
                if self.db.in_transaction: self.db.execute('ROLLBACK')
                raise
            # If interrupted after commit, old anchor refuses next access.
            self.anchor.pin=pin
    def event(self,n,kind,**fields):
        last=self.db.execute('SELECT seq,digest FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        seq,prev=(last[0]+1,last[1]) if last else (1,'0'*64)
        o={'schema_version':1,'mode':'OFFLINE_SIMULATION','nonce':n,'kind':kind,
           'sequence':seq,'previous_digest':prev,**fields}
        self.db.execute('INSERT INTO events VALUES(?,?,?,?)',(seq,n,canonical(o),digest(o)))
    def _authority(self,a,pin,now):
        shape(a,'generation valid_from valid_until revoked_nonces')
        sha(pin); require(digest(a)==pin,'AUTHORITY_PIN')
        require(type(a['generation']) is int and 0<=a['generation']<=2**53-1,'GENERATION')
        require(type(a['revoked_nonces']) is list,'REVOCATION')
        for n in a['revoked_nonces']: uid(n)
        require(len(set(a['revoked_nonces']))==len(a['revoked_nonces']),'REVOCATION')
        t=stamp(now); start=stamp(a['valid_from']); end=stamp(a['valid_until'])
        require(start<end,'AUTHORITY_TIME')
        old=self.db.execute('SELECT generation,pin,last_time FROM authority WHERE id=1').fetchone()
        require(old is None or (t>=old[2] and (a['generation']>old[0] or (a['generation']==old[0] and pin==old[1]))),'AUTHORITY_ROLLBACK')
        # A trusted observation is committed before the action is judged,
        # including expiry. Invalid/unpinned observations never advance state.
        self.db.execute('INSERT OR REPLACE INTO authority VALUES(1,?,?,?)',(a['generation'],pin,t))
        return t,start,end
    @contextmanager
    def _authorized(self,a,pin,now):
        with self.anchor.lock:
            with self.tx():
                t,start,end=self._authority(a,pin,now)
            require(start<=t<end,'AUTHORITY_TIME')
            with self.tx():
                yield t
    def reserve(self,r,p,a,*,approval_pin,authority_pin,now,manifest_bytes,manifest_pin):
        with self._authorized(a,authority_pin,now) as t:
            shape(r,'mode nonce root manifest_digest created_at')
            shape(p,'mode request_digest authority_digest generation approved_at valid_from valid_until')
            require(r['mode']==p['mode']=='OFFLINE_SIMULATION','MODE')
            uid(r['nonce']); sha(r['root']); sha(r['manifest_digest']); sha(approval_pin); sha(manifest_pin)
            require(type(manifest_bytes) is bytes and len(manifest_bytes)<=2097152,'MANIFEST_BYTES')
            require(hashlib.sha256(manifest_bytes).hexdigest()==manifest_pin==r['manifest_digest'],'MANIFEST_PIN')
            require(digest(p)==approval_pin and p['request_digest']==digest(r) and p['authority_digest']==authority_pin,'APPROVAL_PIN')
            require(type(p['generation']) is int and p['generation']==a['generation'],'GENERATION')
            start=stamp(p['valid_from']); end=stamp(p['valid_until'])
            require(stamp(a['valid_from'])<=start<=t<end<=stamp(a['valid_until']) and 0<end-start<=900 and stamp(r['created_at'])<=stamp(p['approved_at'])<=start,'APPROVAL_TIME')
            n=r['nonce']; require(n not in a['revoked_nonces'],'REVOKED')
            require(not self.db.execute('SELECT 1 FROM runs WHERE nonce=?',(n,)).fetchone(),'REPLAY')
            busy=self.db.execute("SELECT 1 FROM runs WHERE root=? AND state IN ('reserved','baseline','scenario','quarantined')",(r['root'],)).fetchone()
            state='denied' if busy else 'reserved'
            self.db.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,0,?)',(n,r['root'],digest(r),approval_pin,end,p['generation'],state,t))
            self.event(n,state)
        return state
    def simulate(self,n,phase,a,*,authority_pin,now,outcome):
        with self._authorized(a,authority_pin,now) as t:
            uid(n); require(phase in ('baseline','scenario') and outcome in ('completed','unknown','refused'),'SIMULATION')
            row=self.db.execute('SELECT state,reservations,expires,generation,last_time FROM runs WHERE nonce=?',(n,)).fetchone()
            require(row is not None,'UNKNOWN')
            state,count,expiry,generation,last=row
            require(state==('reserved' if phase=='baseline' else 'baseline') and count<2,'ORDER')
            require(t>=last and t<expiry and generation==a['generation'] and n not in a['revoked_nonces'],'AUTHORITY')
            new='quarantined' if outcome=='unknown' else ('denied' if outcome=='refused' else ('baseline' if phase=='baseline' else 'scenario'))
            self.db.execute('UPDATE runs SET state=?,reservations=?,last_time=? WHERE nonce=?',(new,count+1,t,n))
            self.event(n,'simulated_attempt',phase=phase,outcome=outcome,simulated_reservations=count+1)
        return new
    def finish(self,n):
        uid(n)
        with self.tx():
            row=self.db.execute('SELECT state FROM runs WHERE nonce=?',(n,)).fetchone()
            require(row is not None and row[0]=='scenario','NOT_FINISHED')
            self.db.execute("UPDATE runs SET state='released' WHERE nonce=?",(n,))
            self.event(n,'simulated_release')
    def receipt(self,n):
        uid(n)
        with self.tx():
            row=self.db.execute('SELECT state,reservations FROM runs WHERE nonce=?',(n,)).fetchone()
            require(row is not None,'UNKNOWN')
            events=[]; prev='0'*64; count=0
            for seq,nonce,b,h in self.db.execute('SELECT seq,nonce,payload,digest FROM events ORDER BY seq'):
                o=parse(b); count+=1
                require(seq==count==o['sequence'] and nonce==o['nonce'] and o['previous_digest']==prev and digest(o)==h,'EVIDENCE_CHANGED')
                prev=h
                if nonce==n: events.append(o)
            require(bool(events),'EVIDENCE_MISSING')
            return {'mode':'OFFLINE_SIMULATION','state':row[0],'simulated_reservations':row[1],
                'native_starts':0,'native_completions':0,'native_execution_authorized':False,
                'containment_qualified':False,'security_verdict':None,'events':events,
                'ledger_event_count':count,'ledger_event_head':prev,'fixture_anchor':self.anchor.pin}
