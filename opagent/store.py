"""Durable state in one SQLite file: event inbox, step checkpoints, action ledger, memory, approvals, follow-ups.

Two rules keep work exactly-once:
1. An event is recorded by its id before any work. A second delivery of the same id is a no-op.
2. An outside action is written to the ledger as `intent` with its key before the call and as `done` after it.
   After a crash an `intent` is retried with the SAME key, so the other side can recognise it.
"""
import json
import sqlite3
import threading

SCHEMA = """
create table if not exists events(id text primary key, kind text, payload text, vtime text, state text default 'new',
  parent text, seq integer, n_seen integer default 1);
create table if not exists steps(id text primary key, event_id text, agent text, turn integer, output text, meta text, done integer default 0);
create table if not exists ledger(key text primary key, tool text, args text, state text, result text, vtime text, event_id text, agent text,
  attempts integer default 0, person text, lead text);
create table if not exists memory(id integer primary key autoincrement, scope text, subject text, key text, value text, source text, vtime text,
  agent text, commitment integer default 0, replaced_by integer, replaced_at text, forgotten_at text);
create table if not exists approvals(id text primary key, action text, state text, reason text, vtime text, decided_at text, note text,
  external_id text, event_id text, agent text);
create table if not exists followups(id integer primary key autoincrement, lead text, person text, due text, why text, state text default 'open', event_id text);
create table if not exists messages(id integer primary key autoincrement, lead text, person text, direction text, subject text, body text, vtime text,
  evidence text, ref text, versions text);
create table if not exists kv(k text primary key, v text);
"""


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("pragma synchronous=full")
        self.db.executescript(SCHEMA)

    def q(self, sql, *a):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    def one(self, sql, *a):
        r = self.q(sql, *a)
        return r[0] if r else None

    def x(self, sql, *a):
        with self.lock:
            return self.db.execute(sql, a)

    # -- key/value --
    def get(self, k, default=None):
        r = self.one("select v from kv where k=?", k)
        return json.loads(r["v"]) if r else default

    def set(self, k, v):
        self.x("insert into kv values(?,?) on conflict(k) do update set v=excluded.v", k, json.dumps(v))

    # -- events --
    def add_event(self, eid, kind, payload, vtime, parent=None):
        with self.lock:
            if self.one("select id from events where id=?", eid):
                self.x("update events set n_seen=n_seen+1 where id=?", eid)
                return False
            seq = (self.one("select coalesce(max(seq),0) m from events") or {"m": 0})["m"] + 1
            self.x("insert into events(id,kind,payload,vtime,parent,seq) values(?,?,?,?,?,?)", eid, kind, json.dumps(payload), vtime, parent, seq)
            return True

    def pending_events(self):
        rows = self.q("select * from events where state='new' order by case when kind in ('owner.changed','approval.decided') then 0 when kind='mail.received' then 1 else 2 end, seq")
        for r in rows:
            r["payload"] = json.loads(r["payload"])
        return rows

    def finish_event(self, eid, state="done"):
        self.x("update events set state=? where id=?", state, eid)

    # -- step checkpoints: a model answer is stored before it is acted on, so a restart acts on the same answer --
    def step(self, sid):
        r = self.one("select * from steps where id=?", sid)
        if r:
            r["output"], r["meta"] = json.loads(r["output"]), json.loads(r["meta"])
        return r

    def save_step(self, sid, event_id, agent, turn, output, meta):
        self.x("insert or ignore into steps(id,event_id,agent,turn,output,meta) values(?,?,?,?,?,?)", sid, event_id, agent, turn,
               json.dumps(output), json.dumps(meta))

    # -- ledger --
    def ledger_get(self, key):
        r = self.one("select * from ledger where key=?", key)
        if r:
            r["args"] = json.loads(r["args"])
            r["result"] = json.loads(r["result"]) if r["result"] else None
        return r

    def ledger_intent(self, key, tool, args, vtime, event_id, agent, person=None, lead=None):
        self.x("insert into ledger(key,tool,args,state,vtime,event_id,agent,person,lead,attempts) values(?,?,?,'intent',?,?,?,?,?,1) "
               "on conflict(key) do update set attempts=attempts+1", key, tool, json.dumps(args), vtime, event_id, agent, person, lead)

    def ledger_done(self, key, result, state="done"):
        self.x("update ledger set state=?, result=? where key=?", state, json.dumps(result), key)

    # -- memory: every entry has a source and a time; a new value replaces the old one and the old one stays readable as history --
    def remember(self, scope, subject, key, value, source, vtime, agent, commitment=False):
        with self.lock:
            old = self.one("select id,value from memory where scope=? and subject=? and key=? and replaced_by is null and forgotten_at is null",
                           scope, subject, key)
            if old and old["value"] == str(value):
                return old["id"]
            cur = self.x("insert into memory(scope,subject,key,value,source,vtime,agent,commitment) values(?,?,?,?,?,?,?,?)",
                         scope, subject, key, str(value), source, vtime, agent, int(bool(commitment)))
            if old:
                self.x("update memory set replaced_by=?, replaced_at=? where id=?", cur.lastrowid, vtime, old["id"])
            return cur.lastrowid

    def recall(self, scope, subject=None, commitments=None):
        sql, a = "select * from memory where scope=? and replaced_by is null and forgotten_at is null", [scope]
        if subject is not None:
            sql += " and subject=?"
            a.append(subject)
        if commitments is not None:
            sql += " and commitment=?"
            a.append(int(commitments))
        return self.q(sql + " order by id", *a)

    def forget(self, subject, vtime, keep=("do_not_contact",)):
        """Blank everything held about a person or team. The do-not-contact mark stays, or the promise to leave them alone is lost."""
        with self.lock:
            rows = self.q("select id,key from memory where subject=? and forgotten_at is null", subject)
            n = 0
            for r in rows:
                if r["key"] in keep:
                    continue
                self.x("update memory set value='[forgotten on request]', source='[forgotten]', forgotten_at=? where id=?", vtime, r["id"])
                n += 1
            n += self.x("update messages set subject='[forgotten]', body='[forgotten on request]' where person=?", subject).rowcount
            return n

    def snapshot(self):
        return {s: self.q("select * from memory where scope=? order by subject,id", s) for s in ("prospect", "work", "business")}
