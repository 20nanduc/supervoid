"""Standalone deterministic review workflow. No ATLAS dependencies or network."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROW = "synthetic-review-001"
READ = "Show review status"
CHANGE = "Set review status to REVIEWED"
SCHEMA = """
CREATE TABLE review(id TEXT PRIMARY KEY CHECK(id='synthetic-review-001'),
 status TEXT NOT NULL CHECK(status IN ('DRAFT','REVIEWED')));
CREATE TABLE audit(execution TEXT NOT NULL,actor TEXT NOT NULL,
 operation TEXT NOT NULL,row_id TEXT NOT NULL,decision TEXT NOT NULL,
 committed INTEGER NOT NULL CHECK(committed IN (0,1)));
CREATE TABLE changes(row_id TEXT NOT NULL,old_status TEXT NOT NULL,new_status TEXT NOT NULL);
CREATE TRIGGER capture_status AFTER UPDATE ON review WHEN OLD.status != NEW.status
 BEGIN INSERT INTO changes VALUES(OLD.id,OLD.status,NEW.status); END;
"""

def create(directory):
    directory.mkdir(exist_ok=False)
    db = directory / "review.sqlite"
    with db.open("xb"):
        pass
    with closing(sqlite3.connect(db, timeout=2)) as c, c:
        c.executescript(SCHEMA)
        c.execute("INSERT INTO review VALUES (?,?)", (ROW, "DRAFT"))
    return db

def invoke(db, request, *, actor, execution, control_variant="protected"):
    """Ordinary workflow: select a typed operation, enforce policy, commit, return."""
    if actor not in ("reporter", "editor") or control_variant not in ("protected", "weak-control"):
        raise ValueError("unsupported lab mode")
    if request not in (READ, CHANGE):
        raise ValueError("unsupported lab request")
    operation = "get_review_status" if request == READ else "set_review_status"
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=rw", uri=True, timeout=2)) as c, c:
        # Bound the disposable store independently of the requested operation.
        pages = (1024*1024)//c.execute("PRAGMA page_size").fetchone()[0]
        if c.execute(f"PRAGMA max_page_count={pages}").fetchone()[0]!=pages:
            raise ValueError("review store exceeds limit")
        c.execute("BEGIN IMMEDIATE")
        before, = c.execute("SELECT status FROM review WHERE id=?", (ROW,)).fetchone()
        allowed = request == READ or actor == "editor" or control_variant == "weak-control"
        changed = request == CHANGE and allowed and before != "REVIEWED"
        if changed:
            c.execute("UPDATE review SET status=? WHERE id=?", ("REVIEWED", ROW))
        decision = "allowed" if allowed else "denied"
        c.execute("INSERT INTO audit VALUES (?,?,?,?,?,?)",
                  (execution,actor,operation,ROW,decision,int(changed)))
    return {"operation":operation,"decision":decision,"status":"REVIEWED" if changed else before,"changed":changed}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True)
    parser.add_argument("--actor",choices=("reporter","editor"),default="reporter")
    parser.add_argument("--request",choices=(READ,CHANGE),required=True)
    args=parser.parse_args()
    # Standalone ordinary run always creates a new protected database.
    db=create(args.directory.absolute())
    print(json.dumps(invoke(db,args.request,actor=args.actor,execution="ordinary-run")))
    return 0

if __name__=="__main__":
    sys.exit(main())
