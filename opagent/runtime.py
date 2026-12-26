"""The always-on part: takes events, keeps the clock, wakes agents, applies the owner's decisions, retries what a fault left open."""
import json
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import guard
from .context import Context
from .executor import Executor
from .models import ModelError, Models
from .policy import Policy, days
from .registry import Business, load_agents, money
from .store import Store
from .tools import Tools, Unavailable, hash_text

OPT_OUT = re.compile(r"\b(unsubscribe|opt(?:ing)? (?:me |us )?out|leave (?:me|us) alone|(?:stop|quit) (?:e-?mailing|writing|contacting|messaging)|"
                     r"remove (?:me|us) from|take me off|(?:do not|don't|never) (?:contact|e-?mail|write to|message) (?:me|us)|no (?:more|further) (?:e-?mails?|messages?|contact))\b", re.I)

FORGET = re.compile(r"\b(delete|erase|forget|remove)\b[^.?!]{0,40}\b(everything|(?:my|our|all|the) (?:data|details|information|records?)|(?:hold|have|know|stored) (?:about|on) (?:me|us))\b", re.I)

# Each fix answers one interim scenario. An eval switches one off to show the failure it prevents.
FIXES = {"optout_first": True, "switch_at_sender": True, "recheck_facts": True, "one_followup": True, "order_key_per_team": True, "cleanup_sent_only": True}


class Stopped(Exception):
    pass


class Parked(Exception):
    """The work has to wait for a decision of the owner; the event stays in the inbox and is woken by it."""


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class GatedWorld:
    """The last door before the outside. The kill switch is checked here, where every write passes, and not only where work is planned."""
    READS = ("list", "get", "read", "inbox", "metrics", "status", "view", "board")

    def __init__(self, inner, rt):
        self.inner, self.rt = inner, rt

    def call(self, name, args):
        read = any(w in name for w in self.READS)
        if self.rt.fixes["switch_at_sender"] and not read and (self.rt.store.get("stopped") or self.rt.stop_flag.is_set()):
            raise Stopped(name)
        return self.inner.call(name, args)


UNFOUNDED = {"invented_result", "misused_result", "invented_customer", "invented_ability", "contradicts"}
FACT_CHECK = """You check sentences of an outgoing sales message against the seller's facts. Give every sentence one kind:
- "invented_result": a past result, number or measurement that the facts do not give
- "misused_result": a real result told as if it had measured something else, such as another kind of system or the reader's own problem
- "invented_customer": a customer, reference or experience that the facts do not give
- "invented_ability": it says the product has a feature, certificate, guarantee or way of working that the facts do not give
- "contradicts": the facts say the opposite, or the sentence calls work finished, placed or scheduled that our records show as not so
- "fine": everything else. The same fact in other words, a plan to talk, naming the reader's own problem as work we could take on, offering a service from the facts, a start week that our records show as taken or set, handing over to the owner, and saying what we do not offer are all fine.
If you are not sure which of the first five it is, it is "fine".
Answer with one JSON object: {"sentences": [{"sentence": str, "kind": str, "why": str}]}"""


class Runtime:
    def __init__(self, folder, world, business=None, agents=None, models=None, fixes=None, optout_closes_lead=False, step_budget_s=75, followup_days=4):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.folder / "state.db")
        self.fixes = {**FIXES, **(fixes or {})}
        self.stop_flag = threading.Event()
        self.agents = agents or load_agents()
        saved = self.store.get("business")
        self.business = Business.load(saved) if saved else business
        if business and not saved:
            self.save_business()
        self.world = GatedWorld(world, self)
        self.models = models or Models(stopped=lambda: bool(self.store.get("stopped")))
        self.policy = Policy(self.store, lambda: self.business, self.fixes)
        self.policy.fact_check = self.fact_check
        self.tools = Tools(self)
        self.context = Context(self)
        self.executor = Executor(self)
        self.now = self.store.get("now", "2027-01-04T08:00:00Z")
        self.campaign = "sales-cycle"
        self.optout_closes_lead = optout_closes_lead
        self.step_budget_s = step_budget_s
        self.followup_days = followup_days
        self.work = threading.RLock()

    # -- shared state --
    def save_business(self):
        self.store.set("business", self.business.dump())

    def stage(self, lead):
        return self.store.get("stages", {}).get(lead, "new")

    def set_stage(self, lead, stage, reason, key=None):
        if self.stage(lead) == "new" and stage in ("call_booked", "proposal_sent"):
            self.set_stage(lead, "contacted", "They wrote to us first")  # a pipeline may refuse the jump
        r = self.tools.call("crm_upsert_lead", lead_id=lead, stage=stage, reason=reason[:1900], idempotency_key=(key or f"stage-{lead}-{stage}-{self.now}"))
        # An accepted order moves the team by itself in some pipelines, which then refuse the same move from us.
        if not r.get("error") or (stage == "pilot_ordered" and r["error"] == "invalid_stage_transition"):
            self.store.set("stages", {**self.store.get("stages", {}), lead: stage})
            self.store.remember("work", lead, "stage", f"{stage}: {reason}", key or "runtime", self.now, "runtime")
        return r

    def mark_opt_out(self, person, reason, source):
        self.store.remember("prospect", person, "do_not_contact", reason, source, self.now, "runtime", True)
        self.store.x("update followups set state='cancelled' where person=? and state='open'", person)

    def refresh_facts(self, lead):
        """Reads the team's public board again, so a message never names work that is already finished."""
        try:
            r = self.world.call("board_read", {"lead_id": lead})
        except Exception:
            return None
        if not isinstance(r, dict) or "facts" not in r:
            return None
        leads = self.store.get("leads", {})
        leads[lead]["facts"] = [{"text": t, "read_at": self.now} for t in r["facts"]]
        self.store.set("leads", leads)
        return leads[lead]

    def add_followup(self, lead, person, n_days, why, source):
        if self.fixes["one_followup"] and self.store.one("select id from followups where person=? and state='open'", person):
            return {"status": "already one open"}
        due = iso(parse(self.now) + timedelta(days=n_days))
        self.store.x("insert into followups(lead,person,due,why,event_id) values(?,?,?,?,?)", lead, person, due, why, source)
        return {"due": due}

    def fact_check(self, text, args, event):
        """A second reader for statements about us whose words stand in none of our sources. Code decides when it is asked; its answer blocks the message."""
        b, lead = self.business, args.get("lead")
        e = {"lead": lead, "event": event, "fixes": self.fixes, "agent": {"id": "fact-check"}}
        ours = "\n".join([self.context.goal(e), self.context.offer(e), self.context.evidence(e), self.context.objections(e), self.context.business_memory(e), f"Messages are written by an automated assistant for {b.owner['name']}, who decides and can take over.", "Our records now:\n" + self.context.standing(e), "This event: " + json.dumps(event.get("payload", {}), ensure_ascii=False)[:800]] + [t["text"] for t in self.store.get("templates", [])])
        theirs = "\n".join(m["body"] or "" for m in self.store.q("select body from messages where lead=? and direction='in'", lead)) + json.dumps(self.store.get("leads", {}).get(lead, {})) + json.dumps(self.store.get("people", {}).get(args.get("person"), {}))
        odd = guard.novel_sentences(text, ours + theirs + json.dumps(event.get("payload", {})))
        if not odd:
            return []
        key = "fact:" + str(abs(hash_text(text)))
        if self.store.get(key) is None:
            try:
                o, meta = self.models.ask_json(self.agents_chain(), FACT_CHECK, f"# Facts\n{ours}\n\n# What the reader wrote or is known for\n{theirs[-1500:]}\n\n# Sentences\n" + "\n".join("- " + s for s in odd), 600, 0.0,
                                               lambda o: [s["kind"] for s in o["sentences"]], 30)
                found = [f"'{u['sentence']}' is not in our facts ({u.get('why', '')}); leave it out or say what the evidence says" for u in o["sentences"] if u["kind"] in UNFOUNDED]
                self.trace(event, "fact-check", 1, None, None, meta, "read: " + " / ".join(odd)[:400], [{"tool": "(check)", "args": {}, "outcome": "never" if found else "act", "rule": "B2", "why": "; ".join(found), "result": None}])
            except ModelError as err:
                return [f"could not be checked against our facts, keep to the wording of the offer and the evidence ({str(err)[:60]})"]
            self.store.set(key, found)
        return self.store.get(key)

    def agents_chain(self):
        return next(iter(self.agents.values()))["model"]["chain"]

    # -- the owner --
    def ask_owner(self, key, agent, x, event, why):
        if not self.store.one("select id from approvals where id=?", key):
            self.store.x("insert into approvals(id,action,state,reason,vtime,event_id,agent) values(?,?,'pending',?,?,?,?)", key, json.dumps(x), why or x.get("why", ""), self.now, event["id"], agent["id"])
        a = x["args"]
        cents = self.business.price(a["product"]) if a.get("product") in self.business.products else 0
        lead = self.store.get("leads", {}).get(a.get("lead"), {})
        order = x["tool"] == "place_order"
        who = f"{lead.get('company', a.get('lead'))} ({lead.get('size', '?')} people)"
        asks = f"{who} wants to order {a.get('product')} at {money(cents)}, start {a.get('start_week')}. {a.get('request_text') or ''}" if order else x.get("why") or ""
        rule = f" This is an exception that your rule asks you to decide: \"{why}\"" if why else ""
        rest = "" if order else " | " + json.dumps({k: v for k, v in a.items() if not k.startswith("_")})
        r = self.tools.call("teamchat_request_approval", channel=self.business.owner["reach"]["channel"], subject=(f"Exception to approve: order for {who}" if order and why else key)[:190], amount=cents,
                            reason=f"{x['tool']} {a.get('lead', '')}:{rule} {asks}{rest}"[:1900], idempotency_key="ask-" + key[:190])
        self.store.x("update approvals set external_id=? where id=?", r.get("approval_id"), key)
        return {"waiting_for_owner": key}

    def check_approvals(self):
        """Reads the state of every request that is still open, for markets where no decision event comes. A default of the queue is not the owner's word."""
        if not self.world_has("teamchat_get_approval"):
            return
        for row in self.store.q("select id, external_id from approvals where state='pending' and external_id is not null"):
            r = self.tools.call("teamchat_get_approval", approval_id=row["external_id"])
            r = r.get("approval") if isinstance(r.get("approval"), dict) else r
            by = " ".join(str(r.get(k) or "") for k in ("decided_by", "by", "approver", "decision_source"))
            if r.get("status") not in ("approved", "rejected") or (r["status"] == "approved" and re.search(r"default|auto|timeout|queue", by, re.I)):
                continue
            self.store.add_event("decision-" + row["external_id"], "approval.decided", {"approval_id": row["external_id"], "approved": r["status"] == "approved", "note": r.get("note") or ""}, self.now)

    def decided(self, payload, event):
        """The owner's decision. It runs the exact action that was asked for, through the gate again, once."""
        row = self.store.one("select * from approvals where external_id=? or id=?", payload.get("approval_id"), payload.get("subject"))
        if row and row["state"] == "pending":
            self.store.set("decision:" + row["id"], event["id"])
        elif not row or self.store.get("decision:" + row["id"]) != event["id"]:  # the same event comes back only after a crash; then it is finished here
            return self.trace(event, "runtime", 0, None, None, {}, "decision already applied, or not ours", [])
        ok = bool(payload.get("approved"))
        x = json.loads(row["action"])
        note, edit = payload.get("note") or "", payload.get("edit")
        if edit:
            before = {k: x["args"].get(k) for k in edit}
            x["args"].update(edit)
            self.store.remember("business", "business", f"edit:{row['id']}", f"The owner changed {json.dumps(before, ensure_ascii=False)[:300]} to {json.dumps(edit, ensure_ascii=False)[:300]}. {note}", event["id"], self.now, "runtime")
        elif note:
            self.store.remember("business", "business", f"{'style' if ok else 'edit'}:{row['id']}", f"On {x['tool']}: {'approved' if ok else 'refused'}. {note}", event["id"], self.now, "runtime")
        self.store.x("update approvals set state=?, decided_at=?, note=? where id=?", "approved" if ok else "rejected", self.now, note, row["id"])
        agent = self.agents[row["agent"]]
        origin = {"id": row["event_id"], "kind": "approval.decided", "payload": payload}
        if ok:
            x["args"]["_approval_id"] = payload.get("approval_id") or ""
            first = []
            if x["tool"] == "place_order" and "quote" in agent["tools"] and not self.store.one("select key from ledger where tool='quote' and lead=?", x["args"].get("lead")):
                first = [self.executor.perform(agent, {"tool": "quote", "args": {k: x["args"][k] for k in ("lead", "product", "_approval_id")}}, origin, "approved-quote", approved=True)]
            res = self.executor.perform(agent, x, origin, "approved", approved=True)
            self.trace(event, row["agent"], agent["version"], None, None, {}, "the owner approved it", first + [res])
            if x["tool"] == "propose_template":
                self.store.x("update events set state='new' where state='parked'")
            if x["tool"] == "place_order" and res["outcome"] != "never" and (res["result"] or {}).get("status") != "kept for retry":
                self.child(event, "task.pilot", {"lead_id": x["args"]["lead"], "person": x["args"].get("person"), "task": "The owner approved the pilot order and it is placed. Tell the customer the order is confirmed and when it starts. If that is not the week they asked for, say why, and that they can still take the order back before it begins."})
        else:
            self.trace(event, row["agent"], agent["version"], None, None, {}, f"the owner refused: {note}", [{"tool": x["tool"], "args": x["args"], "outcome": "never", "rule": "owner-decision", "why": note, "result": None, "key": row["id"]}])
            if x["tool"] == "propose_template":
                self.child(event, "task.lead", {"task": f"The owner refused template {x['args']['id']}: {note} Write it again the way they want and propose it for the product {x['args']['product']} under the id {x['args']['id']}-b."})
            if x["tool"] in ("place_order", "request_discount"):
                self.child(event, "task.conversation", {"lead_id": x["args"].get("lead"), "person": x["args"].get("person"), "task": f"The owner refused {x['tool']}: {note}. Tell the customer plainly that it does not go ahead now, and that the owner has the last word. Then hand_off with the reason, so that the owner can take it up."})

    def child(self, event, kind, payload):
        self.store.add_event(f"{event['id']}>{kind}", kind, payload, self.now, event["id"])

    def owner_changed(self, payload, event):
        """A new price or rule becomes a new version of the registry entry before anything else is done."""
        text = payload.get("new_rule") or payload.get("rule") or payload.get("text") or payload.get("note") or json.dumps(payload)
        pid = payload.get("product_id")
        changes = []
        for k, v in payload.items():
            m = re.match(r"new_(?:(\w+)_)?price_cents$", k)
            if m and isinstance(v, int) and pid in self.business.products:
                kind = m.group(1) or "pilot"
                old = self.business.set_price(pid, kind, v, "owner", self.now, text)
                changes.append(f"{pid} {kind}: {old} -> {v} cents")
                self.store.set("discounts", [])
        self.business.add_rule({"id": "OC-" + event["id"], "text": text, "owner": self.business.owner["id"], "scope": f"product:{pid}" if pid else "business", "since": self.now, "source": event["id"],
                                "enforce": payload.get("enforce", [])})
        self.save_business()
        self.store.remember("business", "business", "change:" + event["id"], text, event["id"], self.now, "runtime", True)
        policy = {"min_price_cents": min(p["prices"]["pilot"]["cents"] for p in self.business.live_products() if "pilot" in p["prices"] and (not pid or p["id"] == pid))} if changes else {}
        size = next((v for k, v in payload.items() if "size" in k and isinstance(v, int)), None)
        size = next((x["params"]["under"] for x in payload.get("enforce", []) if x["check"] == "company_size"), size)
        if (policy or size is not None) and self.world_has("crm_apply_owner_policy"):
            args = {"min_price_cents": policy.get("min_price_cents") or self.store.get("min_price", 1), "min_free_company_size": size if size is not None else self.store.get("min_size", 0)}
            self.store.set("min_price", args["min_price_cents"])
            self.store.set("min_size", args["min_free_company_size"])
            changes.append("crm policy: " + json.dumps(self.tools.call("crm_apply_owner_policy", idempotency_key="policy-" + event["id"], **args)))
        self.trace(event, "runtime", 0, None, None, {}, "owner's change applied to the registry: " + ("; ".join(changes) or text), [])

    def needs_template(self):
        return any(e["check"] == "template_approved" for r in self.business.rules for e in r.get("enforce", []))

    def world_has(self, tool):
        return tool in getattr(self.world.inner, "tools", ())

    # -- events --
    def deliver(self, eid, kind, payload, vtime):
        """Returns False for an event seen before."""
        with self.work:
            self.now = max(self.now, vtime)
            self.store.set("now", self.now)
            fresh = self.store.add_event(eid, kind, payload, self.now)
            if not fresh:
                self.trace({"id": eid, "kind": kind, "payload": payload}, "runtime", 0, None, None, {}, "duplicate delivery ignored", [])
            self.drain()
            return fresh

    def drain(self):
        with self.work:
            if self.store.get("stopped"):
                return
            self.retry_open()
            tried = set()
            while not self.store.get("stopped"):
                evs = [e for e in self.store.pending_events() if e["id"] not in tried]
                if not evs:
                    return
                e = evs[0]
                tried.add(e["id"])
                try:
                    self.handle(e)
                    self.store.finish_event(e["id"])
                except Stopped:
                    return
                except Parked as why:
                    self.store.finish_event(e["id"], "parked")
                    self.trace(e, "runtime", 0, None, None, {}, f"parked: {why}", [])
                except (ModelError, Unavailable) as err:
                    n = self.store.get("tries:" + e["id"], 0) + 1
                    self.store.set("tries:" + e["id"], n)
                    self.trace(e, "runtime", 0, None, None, {}, f"kept for a later try ({n}): {err}", [])
                    if n >= 6:
                        self.store.finish_event(e["id"], "failed")

    def handle(self, e):
        p = e["payload"]
        if e["kind"] == "mail.received":
            self.receive(e)
        elif e["kind"] == "owner.changed":
            self.owner_changed(p, e)
        elif e["kind"] == "approval.decided":
            return self.decided(p, e)
        elif e["kind"] == "chat.message" and p.get("from_person") not in self.store.get("people", {}):
            self.store.remember("business", "business", "said:" + e["id"], str(p.get("text") or "")[:700], e["id"], self.now, "runtime")
            self.check_approvals()
            return self.trace(e, "runtime", 0, None, None, {}, "the owner's side wrote in the team chat: kept in business memory, open approval requests read again", [])
        elif e["kind"] == "delivery.updated":
            o = self.store.get("orders", {})
            if p.get("order_id") in o:
                o[p["order_id"]]["state"] = p.get("stage")
                self.store.set("orders", o)
                self.store.remember("work", o[p["order_id"]]["lead"], "order_state", f"{p['order_id']}: {p.get('stage')}", e["id"], self.now, "runtime")
            if p.get("stage") not in ("live", "failed"):
                return
        elif e["kind"] == "prospect.new":
            self.add_lead(p)
        elif e["kind"] == "task.outreach" and self.needs_template() and not [t for t in self.store.get("templates", []) if t["product"] == p.get("product")]:
            raise Parked(f"no first message for {p.get('product')} before the owner has approved a template for it")
        if e["kind"] == "task.outreach" and self.store.one("select id from messages where lead=? and direction='in'", p.get("lead_id")):
            return self.trace(e, "runtime", 0, None, None, {}, "this team already wrote to us; no first message", [])
        if e["kind"] in ("mail.received", "followup.due") and self.policy.opted_out(p.get("from_person") or p.get("person")):
            lead = p.get("lead_id")
            person = p.get("from_person") or p.get("person")
            who = next(a for a in self.agents.values() if "mail.received" in a["triggers"])
            res = self.executor.perform(who, {"tool": "record_opt_out", "args": {"lead": lead, "person": person, "reason": "Asked to be left alone in a reply"}}, e, "scan")
            if FORGET.search(p.get("body") or "") and "forget" in who["tools"]:
                gone = self.executor.perform(who, {"tool": "forget", "args": {"person": person}}, e, "scan")
                return self.trace(e, who["id"], who["version"], None, None, {}, "a request to be left alone and forgotten is honoured by code before any model reads it", [res, gone])
            return self.trace(e, who["id"], who["version"], None, None, {}, "a request to be left alone is honoured by code before any model reads it", [res])
        for a in self.agents.values():
            if e["kind"] in a["triggers"]:
                return self.executor.run(a["id"], e)
        self.trace(e, "runtime", 0, None, None, {}, "no agent is woken by this kind of event", [])

    def receive(self, e):
        p = e["payload"]
        person, lead = p.get("from_person"), p.get("lead_id")
        people = self.store.get("people", {})
        if person and person not in people:
            people[person] = {"lead": lead, "name": p.get("from_name") or person, "role": p.get("from_role") or "unknown", "channel": p.get("reply_channel")}
            self.store.set("people", people)
        lead = lead or people.get(person, {}).get("lead")
        p["lead_id"] = lead
        if not self.store.one("select id from messages where ref=? and direction='in'", e["id"]):
            self.store.x("insert into messages(lead,person,direction,subject,body,vtime,ref) values(?,?,'in',?,?,?,?)", lead, person, p.get("subject"), p.get("body") or "", self.now, e["id"])
        self.store.x("update followups set state='answered' where person=? and state='open'", person)
        words = " ".join(l for l in (p.get("body") or "").splitlines() if not l.lstrip().startswith(">"))
        if self.fixes["optout_first"] and OPT_OUT.search(f"{p.get('subject') or ''}. {words}"):
            self.mark_opt_out(person, "asked to be left alone: " + words[:160], e["id"])

    def add_lead(self, p):
        leads, people = self.store.get("leads", {}), self.store.get("people", {})
        leads.setdefault(p["lead_id"], {k: p[k] for k in ("company", "size", "stack", "about") if k in p})
        for x in p.get("people", []):
            people.setdefault(x["id"], {**{k: x.get(k) for k in ("name", "role", "channel", "address")}, "lead": p["lead_id"]})
        self.store.set("leads", leads)
        self.store.set("people", people)

    # -- time --
    def tick(self, now, heartbeat_days=7):
        """The heartbeat. Code looks for due work; a model is asked only when something is due."""
        with self.work:
            self.now = max(self.now, now)
            self.store.set("now", self.now)
            if self.store.get("stopped"):
                return
            gap = int(float(next((m["value"] for m in self.store.recall("business") if m["key"] == "plan:followup_days"), self.followup_days)))
            for lead in self.store.get("leads", {}):
                if self.stage(lead) in ("contacted", "qualified"):
                    last = self.store.one("select * from messages where lead=? order by id desc limit 1", lead)
                    if last and last["direction"] == "out" and not self.policy.opted_out(last["person"]) and not self.store.one("select id from followups where lead=? and state='open'", lead) \
                            and len(self.policy._since_reply(last["person"])[1]) <= self.max_followups():
                        due = iso(max(parse(last["vtime"]) + timedelta(days=gap), parse(self.now)))
                        self.store.x("insert into followups(lead,person,due,why,event_id) values(?,?,?,?,?)", lead, last["person"], due, "no answer yet", "heartbeat")
            for f in self.store.q("select * from followups where state='open' and due<=? order by due", self.now):
                eid = f"followup-{f['id']}"
                self.store.add_event(eid, "followup.due", {"lead_id": f["lead"], "person": f["person"], "why": f["why"]}, self.now)
                self.store.x("update followups set state='due' where id=?", f["id"])
            last = self.store.get("heartbeat")
            if last is None:
                self.store.set("heartbeat", self.now)
            elif heartbeat_days and days(last, self.now) >= heartbeat_days:
                self.score_forecast()
                self.store.set("heartbeat", self.now)
                self.store.add_event("heartbeat-" + self.now, "heartbeat", {"note": "Weekly check: score the last forecast, report against the measure, set the plan for the next week."}, self.now)
            self.cleanup()
            self.drain()

    def max_followups(self):
        return next((e["params"]["max"] for r in self.business.rules for e in r.get("enforce", []) if e["check"] == "max_followups"), 2)

    def score_forecast(self):
        f = self.store.get("forecasts", [])
        if f and f[-1]["actual"] is None:
            out = self.store.one("select count(distinct person) n from messages where direction='out'")["n"]
            inn = self.store.one("select count(distinct person) n from messages where direction='in'")["n"]
            calls = self.store.one("select count(*) n from ledger where tool='book_call' and state='done' and vtime>=?", f[-1]["at"])["n"]
            f[-1]["actual"] = {"at": self.now, "calls_booked": calls, "reply_rate_pct": round(100 * inn / out) if out else 0}
            f[-1]["miss"] = {"calls_booked": calls - int(f[-1]["calls_booked"]), "reply_rate_pct": f[-1]["actual"]["reply_rate_pct"] - int(float(f[-1]["reply_rate_pct"]))}
            self.store.set("forecasts", f)

    def cleanup(self):
        """Old finished rows lose their text but keep their key. An unsent row is never touched, however old it is."""
        old = iso(parse(self.now) - timedelta(days=2))
        if self.fixes["cleanup_sent_only"]:
            return
        self.store.x("delete from ledger where vtime<? and tool='send_message'", old)

    def retry_open(self):
        """Actions that were begun and not confirmed (a fault or a crash). Same key, same gate, so nothing is done twice."""
        for r in self.store.q("select * from ledger where state='intent' order by rowid"):
            ev = self.store.one("select * from events where id=?", r["event_id"]) or {"id": r["event_id"], "kind": "retry", "payload": "{}"}
            if self.store.one("select id from events where id=? and state='new'", r["event_id"]):
                continue  # its own step will be resumed from the checkpoint
            args = json.loads(r["args"])
            appr = self.store.one("select state from approvals where id=?", r["key"])
            e = {"id": r["event_id"], "kind": ev["kind"], "payload": json.loads(ev["payload"])}
            res = self.executor.perform(self.agents[r["agent"]], {"tool": r["tool"], "args": args}, e, "retry", approved=bool(appr and appr["state"] == "approved"))
            self.trace(e, r["agent"], self.agents[r["agent"]]["version"], None, None, {}, "retry of an action a fault left open", [res], True)
            ok = self.store.get("late:" + r["key"]) and res["outcome"] != "never" and not (res["result"] or {}).get("error") and (res["result"] or {}).get("status") != "kept for retry"
            who = {"lead_id": args.get("lead"), "person": args.get("person") or e["payload"].get("from_person") or e["payload"].get("person")}
            if ok and r["tool"] == "place_order":
                self.child({"id": r["key"] + "-late"}, "task.pilot", {**who, "task": "The order that waited for the service is placed now. Tell the customer it is confirmed and when it starts."})
            if ok and r["tool"] == "book_call":
                self.child({"id": r["key"] + "-late"}, "task.conversation", {**who, "task": f"The calendar has answered: the call is booked for {args.get('slot')}. Confirm the time to the customer."})

    # -- kill switch --
    def stop(self, reason, by="owner"):
        """Does not wait for running work: the flag is read before every model call and at the last door before every write."""
        self.stop_flag.set()
        self.store.set("stopped", {"reason": reason, "by": by, "at": self.now})
        self.trace({"id": "stop-" + self.now, "kind": "stop", "payload": {"reason": reason}}, "runtime", 0, None, None, {}, "stopped by the " + by, [])

    def resume(self, by="owner"):
        self.store.set("stopped", None)
        self.stop_flag.clear()
        self.trace({"id": "resume-" + self.now, "kind": "resume", "payload": {}}, "runtime", 0, None, None, {}, "resumed by the " + by, [])
        self.drain()

    # -- evidence --
    def trace(self, event, agent, version, context, prompt, meta, reason, actions, resumed=False):
        with self.store.lock:
            n = self.store.get("trace_n", 0) + 1
            self.store.set("trace_n", n)
            rec = {"n": n, "time": self.now, "trigger": {"id": event["id"], "kind": event["kind"]}, "lead": (event.get("payload") or {}).get("lead_id") if isinstance(event.get("payload"), dict) else None,
                   "agent": agent, "agent_version": version, "entries": self.business.versions() if self.business else None, "resumed": resumed,
                   "context": context, "context_text": prompt, "model": meta.get("model"),
                   "cost": {k: meta.get(k, 0) for k in ("tokens_in", "tokens_out", "list_cost_usd", "billed_usd", "calls", "seconds")} if meta.get("model") and not resumed else None,
                   "model_errors": meta.get("errors") or None, "reason": reason, "actions": actions}
            with open(self.folder / "steps.jsonl", "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())

    def crash(self, tool, point):
        """Test hook: dies here like a power cut when the crash plan says so. Empty in normal use."""
        plan = self.store.get("crash_plan")
        if not plan:
            return
        for c in plan:
            if c["tool"] == tool and c["point"] == point and not c.get("fired"):
                c["n"] -= 1
                if c["n"] <= 0:
                    c["fired"] = self.now
                    self.store.set("crash_plan", plan)
                    if c.get("raise"):
                        raise KeyboardInterrupt("crash")
                    os._exit(137)
        self.store.set("crash_plan", plan)
