"""Separate durable local ledgers. Trusted local host; not a hostile-host boundary."""
from contextlib import closing,contextmanager
from pathlib import Path
import sqlite3
from supervoid_engine_local.store import checked_dir,check_db
from supervoid_engine_runtime_offline import require

OUTBOX="""CREATE TABLE queue (project TEXT NOT NULL, run TEXT NOT NULL, packet BLOB NOT NULL, digest TEXT NOT NULL, ack BLOB, PRIMARY KEY(project,run))"""
RECEIVER="""CREATE TABLE grants (project TEXT PRIMARY KEY, grant_bytes BLOB NOT NULL, revoked INTEGER NOT NULL CHECK(revoked IN (0,1)));
CREATE TABLE accepted (project TEXT NOT NULL, run TEXT NOT NULL, packet BLOB NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(project,run))"""

class Ledger:
    def __init__(self,root,kind,*,create=False):
        require(kind in ("outbox","receiver"),"LEDGER_KIND")
        self.root=Path(root).absolute()
        self.kind=kind
        self.db=self.root/("atlas-"+kind+".sqlite")
        schema=OUTBOX if kind=="outbox" else RECEIVER
        tables=[("table",s.split()[2],s.strip()) for s in schema.split(";")]
        indexes=[("index","sqlite_autoindex_"+t[1]+"_1",None) for t in tables]
        self.expected=sorted(tables+indexes)
        if create:
            checked_dir(self.root.parent)
            self.root.mkdir(exist_ok=False)
            with self.db.open("xb"):pass
            with closing(sqlite3.connect(self.db,timeout=3)) as c:
                c.executescript(schema+";PRAGMA user_version=1;");c.commit()
        with self.transaction():pass

    @contextmanager
    def transaction(self,write=False):
        checked_dir(self.root);check_db(self.db)
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=rw",uri=True,timeout=3)) as c:
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("PRAGMA synchronous=FULL")
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                require(c.execute("PRAGMA user_version").fetchone()==(1,),"LEDGER_VERSION")
                require(c.execute("SELECT type,name,sql FROM sqlite_master ORDER BY type,name").fetchall()==self.expected,"LEDGER_SCHEMA")
                yield c
                c.commit()
            except BaseException:
                c.rollback();raise
