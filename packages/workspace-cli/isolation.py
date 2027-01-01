"""Single-use in-memory SQLite state for an independent test operator.

The operator controls its own counters, actor identity, examiner, revocation and
process boundary. This adapter neither starts an application nor grants access.
"""
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes
import sqlite3
import time

from supervoid_application.evidence import ROLES, canonical, check
from supervoid_application.evidence_cli import load
from supervoid_application.portal_preflight import _digest

from . import lifecycle
from .application_cli import persist

MAX_BYTES = 16 * 1024 * 1024


def _image(connection):
    check(type(connection) is sqlite3.Connection and not connection.in_transaction)
    # A single private main database. Reject attachments, temp tables and
    # file-backed state rather than copying an application's durable store.
    check(connection.execute("PRAGMA database_list").fetchall()==[(0,"main","")])
    pages = connection.execute("PRAGMA page_count").fetchone()[0]
    size = connection.execute("PRAGMA page_size").fetchone()[0]
    check(0<pages*size<=MAX_BYTES)
    image = connection.serialize()
    check(len(image)==pages*size)
    return image


def _private_database(image):
    db = sqlite3.connect(":memory:",cached_statements=0)
    try:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE,True)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA,False)
        db.execute("PRAGMA temp_store=MEMORY")
        db.deserialize(image)
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED,0)
        db.execute(f"PRAGMA max_page_count={MAX_BYTES//db.execute('PRAGMA page_size').fetchone()[0]}")
        check(_image(db)==image)
        return db
    except BaseException:
        db.close()
        raise


class SQLiteControl:
    """Dedicated disposable copy of a prepared, committed in-memory test seed.

    Use one instance per role. Always retain independent audit and readback
    before recovery. A failed boundary consumes the control and withholds the
    state file. The operator must close quarantined copies after investigation.
    """

    def __init__(self, seed):
        self._baseline = _image(seed)
        self._db = _private_database(self._baseline)
        self._store = sha256(token_bytes(32)+self._baseline).hexdigest()
        self._stage = "new"

    @property
    def store_sha256(self):
        return self._store

    @property
    def connection(self):
        check(self._stage in ("prepared","entered","ended"))
        return self._db

    @property
    def quarantined(self):
        return self._stage=="quarantined"

    def _transition(self, expected):
        # Set the failure state before any operation which may throw.
        current,self._stage = self._stage,"quarantined"
        check(current==expected)
        check(canonical(lifecycle._context(*self._pins))==canonical(self._context))
        now = int(time.time())
        check(self._context["binding"]["bound_at"]<=self._last<=now<self._lease["expires"])
        self._last = now
        return now

    def prepare(self, directory, role, *, policy_sha256, expected_plan):
        check(self._stage=="new")
        self._stage = "quarantined"
        self._pins = (Path(directory).absolute(),role,policy_sha256,expected_plan)
        context = self._context = lifecycle._context(*self._pins)
        self._lease = context["lease"]["statement"]
        self._last = context["binding"]["bound_at"]
        check(self._lease["stores"][role]==self._store and _image(self._db)==self._baseline)
        self._subject = context["owner"]["statement"][role]
        self._instance = context["owner"]["statement"]["instances"][role]
        self._output = self._pins[0]/(role+"-state.json")
        check(not self._output.is_symlink() and not self._output.exists())
        if role=="editor":
            # A second store alone cannot establish safe recovery of the first.
            earlier = load(self._pins[0]/"reporter-state.json")
            observed = load(self._pins[0]/"reporter-observation.json")
            lifecycle.check_observation(context["request"],context["owner"]["statement"],
                                        context["lease"],context["binding"],"reporter",observed)
            lifecycle.check_state(self._lease,"reporter",observed,earlier,self._last,int(time.time()))
            check(earlier["quiescent"] and not earlier["revoked"]
                  and earlier["before_sha256"]==earlier["restored_sha256"])
            self._last = earlier["restored"]
        self._prepared = int(time.time())
        check(self._last<=self._prepared<self._lease["expires"])
        self._last = self._prepared
        self._stage = "prepared"

    def record_entry(self, connection, *, actor_id, session_id, execution_id, calls_before):
        self._entered = self._transition("prepared")
        check(connection is self._db and _image(connection)==self._baseline)
        check(dict(actor_id=actor_id,session_id=session_id,execution_id=execution_id)==self._subject)
        check(type(calls_before) is int and calls_before==ROLES.index(self._pins[1]))
        self._before = calls_before
        self._stage = "entered"

    def record_exit(self, connection, *, calls_after):
        self._ended = self._transition("entered")
        check(connection is self._db and type(calls_after) is int and calls_after==self._before+1)
        self._after = calls_after
        self._final_digest = sha256(_image(connection)).hexdigest()
        self._stage = "ended"

    def restore(self, *, quiescent, revoked):
        """After independent examination, restore only this adapter's private copy."""
        self._transition("ended")
        check(quiescent is True and type(revoked) is bool)
        role = self._pins[1]
        observed = load(self._pins[0]/(role+"-observation.json"))
        lifecycle.check_observation(self._context["request"],self._context["owner"]["statement"],
                                    self._context["lease"],self._context["binding"],role,observed)
        check(sha256(_image(self._db)).hexdigest()==self._final_digest)
        self._db.deserialize(self._baseline)
        original = sha256(self._baseline).hexdigest()
        restored = sha256(_image(self._db)).hexdigest()
        check(restored==original)
        self._db.close()
        now = int(time.time())
        check(self._last<=now<self._lease["expires"])
        record = dict(instance_id=self._instance,execution_id=self._subject["execution_id"],
                      lease_id=self._lease["lease_id"],store_sha256=self._store,
                      prepared=self._prepared,entered=self._entered,ended=self._ended,restored=now,
                      calls_before=self._before,calls_after=self._after,
                      before_sha256=original,restored_sha256=restored,
                      quiescent=quiescent,revoked=revoked,observation_sha256=_digest(observed))
        lifecycle.check_state(self._lease,role,observed,record,self._prepared,now)
        persist(self._output,record)
        self._stage = "quarantined" if revoked else "closed"
        return record

    def quarantine(self):
        """Block reuse without discarding a live copy needed for investigation."""
        self._stage = "quarantined"

    def close(self):
        """Discard this private connection. Closing alone never emits a state record."""
        self._db.close()
        if self._stage!="closed":
            self._stage = "quarantined"
