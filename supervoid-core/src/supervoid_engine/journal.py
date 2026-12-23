"""Local append-only transaction records and persistent resource leases."""
import json
from hashlib import sha256
from .identity import comparison
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone

class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,run TEXT NOT NULL,
                kind TEXT NOT NULL,stamp TEXT NOT NULL,data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS event_integrity(seq INTEGER PRIMARY KEY, digest TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS run_integrity(run TEXT PRIMARY KEY, count INTEGER NOT NULL,
                head TEXT NOT NULL, finalized INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS leases(resource TEXT PRIMARY KEY,run TEXT NOT NULL);
            """)
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()
    @staticmethod
    def _digest(previous, row):
        return sha256(json.dumps([previous,*row], separators=(",",":"),ensure_ascii=True).encode()).hexdigest()

    def append(self, run, kind, data):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT count,head,finalized FROM run_integrity WHERE run=?",(run,)).fetchone()
            if old is None and db.execute("SELECT 1 FROM events WHERE run=?",(run,)).fetchone():
                raise ValueError("Legacy history cannot be extended")
            count,head,finalized=old or (0,"",0)
            if finalized:
                raise ValueError("Finalized run cannot be extended")
            stamp=datetime.now(timezone.utc).isoformat()
            encoded=json.dumps(data,allow_nan=False)
            seq=db.execute("INSERT INTO events(run,kind,stamp,data) VALUES(?,?,?,?)",
                           (run,kind,stamp,encoded)).lastrowid
            digest=self._digest(head,(seq,run,kind,stamp,encoded))
            db.execute("INSERT INTO event_integrity VALUES(?,?)",(seq,digest))
            db.execute("INSERT OR REPLACE INTO run_integrity VALUES(?,?,?,?)",
                       (run,count+1,digest,int(kind=="run.finalized")))

    def _integrity(self,db,run):
        head=db.execute("SELECT count,head,finalized FROM run_integrity WHERE run=?",(run,)).fetchone()
        rows=db.execute("""SELECT e.seq,e.run,e.kind,e.stamp,e.data,i.digest FROM events e
                          LEFT JOIN event_integrity i ON e.seq=i.seq WHERE e.run=? ORDER BY e.seq""",(run,)).fetchall()
        if head is None:
            return ("corrupt" if any(r[-1] is not None for r in rows) else "legacy-unverified") if rows else "missing"
        previous=""
        for row in rows:
            previous=self._digest(previous,row[:-1])
            if previous!=row[-1]:
                return "corrupt"
        if not rows or head!=(len(rows),previous,int(rows[-1][2]=="run.finalized")):
            return "corrupt"
        return "verified" if head[2] else "open"

    def integrity(self,run):
        with self.connect() as db:
            db.execute("BEGIN")
            return self._integrity(db,run)
    def acquire(self, resource, run):
        with self.connect() as db:
            return db.execute("INSERT OR IGNORE INTO leases VALUES(?,?)",(resource,run)).rowcount == 1
    def release(self, resource, run):
        with self.connect() as db:
            db.execute("DELETE FROM leases WHERE resource=? AND run=?",(resource,run))
    def snapshot(self, run, after=0):
        with self.connect() as db:
            db.execute("BEGIN")
            integrity=self._integrity(db,run)
            if integrity=="corrupt":
                raise ValueError("Journal integrity failure")
            records = db.execute("SELECT seq,kind,stamp,data FROM events WHERE run=? AND seq>? ORDER BY seq",(run,after)).fetchall()
        return integrity,[dict(seq=s,kind=k,timestamp=t,data=json.loads(d)) for s,k,t,d in records]
    def events(self, run, after=0):
        return self.snapshot(run,after)[1]
    def report(self, run):
        return next((e["data"] for e in reversed(self.events(run)) if e["kind"]=="run.finalized"), None)
    def runs(self):
        with self.connect() as db:
            return [r[0] for r in db.execute("SELECT DISTINCT run FROM events ORDER BY seq")]

    def history(self, application_id, environment, *, identity=None, profile=None, fingerprint_scope=None):
        # Historical summaries are advisory; never re-use authorization or verdicts.
        with self.connect() as db:
            db.execute("BEGIN")
            rows=db.execute("SELECT run,data FROM events WHERE kind='run.finalized' ORDER BY seq").fetchall()
            matches=[]
            for run,data in rows:
                integrity=self._integrity(db,run)
                if integrity=="corrupt":
                    continue
                report=json.loads(data)
                old=report.get("identity",{})
                if (old.get("application_id"),old.get("environment"))!=(application_id,environment):
                    continue
                if profile is not None and report.get("profile")!=profile:
                    continue
                matches.append({"run_id":run,"release":old.get("release"),
                    "workflow_fingerprint":old.get("workflow_fingerprint"),
                    "configuration_fingerprint":old.get("configuration_fingerprint"),
                    "integrity":integrity,"comparability":comparison(identity or {},old,fingerprint_scope,report.get("fingerprint_scope")),
                    "same_release":bool(identity and identity.get("release")==old.get("release"))})
            return matches
