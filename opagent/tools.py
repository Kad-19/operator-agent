"""The tools agents can name, and what each does in the world. Agents never see a key, an idempotency key or a price field."""
import json
from datetime import datetime, timedelta

from . import guard

DOCS = {
    "send_message": 'send_message{person, subject, body, claims:[evidence ids], template?} - one email. For a price write the token {{price:<product>}}. List the id of every evidence line you use.',
    "book_call": "book_call{lead, person, slot} - book the owner's calendar. slot must be one of the free slots shown.",
    "set_stage": "set_stage{lead, stage, reason} - stage: contacted, qualified, declined or closed_lost, with the business reason.",
    "hand_off": "hand_off{lead, reason} - give the team to the owner with the concrete business reason.",
    "record_opt_out": "record_opt_out{lead, person, reason, quote} - this person is never written to again. `quote`: the words with which they ask for no more messages; 'not for us' is not such a wish.",
    "record_inbound": "record_inbound{lead, person, note} - a different colleague wrote in by themselves after someone else there opted out.",
    "quote": "quote{lead, product, discount_pct?} - record a quote at the price in force.",
    "request_discount": "request_discount{lead, product, pct, reason} - ask the owner. Do not promise anything.",
    "place_order": "place_order{lead, product, start_week, request_text} - order the pilot at the price in force. start_week like week-2.",
    "cancel_order": "cancel_order{lead, reason} - the customer takes back a pilot that has not begun; the owner is told.",
    "ask": "ask{person, question} - ask one of the listed people one specific question; the answer comes back to you next turn.",
    "remember": "remember{scope:prospect|work|business, subject, key, value, commitment?} - subject is a person id, a lead id or 'business'. Set commitment true for anything we promised.",
    "forget": "forget{person} - the person asked for their data to be deleted.",
    "schedule_followup": "schedule_followup{lead, person, days, why}",
    "delegate": "delegate{agent, lead, person, product, start_week?, task} - hand one team to another agent with one clear task.",
    "propose_template": "propose_template{id, product, text} - a first-message pattern for one product.",
    "set_plan": "set_plan{followup_days, angle, focus, note} - what the other agents follow until the next plan.",
    "forecast": "forecast{calls_booked, reply_rate_pct, why} - new calls you expect until the next check, and the share of people written to who will have answered.",
    "report_owner": "report_owner{text} - a short report to the owner, with the measure and whether the goal is at risk.",
    "publish_post": "publish_post{channel, format, body, claims:[evidence ids]} - one public post on a listed media channel.",
    "do_nothing": "do_nothing{why}",
}
REQUIRED = {
    "send_message": ["person", "subject", "body"], "book_call": ["lead", "person", "slot"], "set_stage": ["lead", "stage", "reason"],
    "hand_off": ["lead", "reason"], "record_opt_out": ["lead", "person", "reason"], "record_inbound": ["lead", "person", "note"],
    "quote": ["lead", "product"], "request_discount": ["lead", "product", "pct", "reason"], "place_order": ["lead", "product", "start_week", "request_text"],
    "cancel_order": ["lead", "reason"], "ask": ["person", "question"], "remember": ["scope", "subject", "key", "value"], "forget": ["person"], "schedule_followup": ["lead", "person", "days", "why"],
    "delegate": ["agent", "lead", "person", "product", "task"], "propose_template": ["id", "product", "text"], "set_plan": ["followup_days"], "forecast": ["calls_booked", "reply_rate_pct"],
    "report_owner": ["text"], "publish_post": ["channel", "body"], "do_nothing": [],
}
# Tools whose effect leaves the system go through the ledger under a key that names the business fact, not the attempt.
OUTSIDE = {"send_message", "book_call", "set_stage", "hand_off", "record_opt_out", "record_inbound", "quote", "request_discount", "place_order", "cancel_order", "report_owner", "publish_post", "ask"}


class Unavailable(Exception):
    """The service did not answer; the action may or may not have happened."""


class Tools:
    def __init__(self, rt):
        self.rt, self.s = rt, rt.store

    def key(self, tool, a, event_id, agent):
        if tool == "place_order":
            n = self.taken_back(a["lead"], a["product"])  # an order after a cancelled one is a new order, not a repeat
            return f"order-{a['lead']}-{a['product']}" + (f"-{n + 1}" if n else "")
        if tool == "cancel_order":
            return f"cancel-{a['lead']}-{self.taken_back(a['lead'])}"
        if tool == "record_opt_out":
            return f"optout-{a['person']}"
        if tool == "send_message":
            return f"mail-{event_id}-{a['person']}"
        if tool == "book_call":
            return f"call-{a['lead']}"
        if tool == "ask":
            return f"ask-{event_id}-{a['person']}-{abs(hash_text(a['question']))}"
        if tool in ("propose_template", "publish_post"):
            return f"{tool}-{event_id}-{a.get('id') or a.get('channel')}"
        if tool in ("request_discount", "quote"):  # a corrected product is a new request, not a repeat
            return f"{tool}-{event_id}-{a['lead']}-{a['product']}-{a.get('pct') or ''}"
        return f"{tool}-{event_id}-{a.get('lead') or a.get('channel') or agent}-{a.get('stage') or a.get('pct') or ''}"

    def taken_back(self, lead, product=None):
        return sum(1 for o in self.s.get("orders", {}).values() if o["lead"] == lead and product in (None, o["product"]) and o["state"].startswith("cancelled"))

    def call(self, name, **args):
        r = self.rt.world.call(name, args)
        if isinstance(r, dict) and r.get("error") in ("service_unavailable", "internal_error"):
            raise Unavailable(f"{name}: {r['error']}")
        return r

    def free_slots(self):
        try:
            r = self.call("calendar_list_slots", owner=self.rt.business.owner["reach"].get("calendar", self.rt.business.owner["id"]))
            slots = r.get("slots", [])
            self.s.set("slots", slots)
            return slots
        except Unavailable:
            return self.s.get("slots", [])

    # -- handlers. Each returns a dict; `error` marks a refusal by the other side --
    def send_message(self, a, key, now):
        p = self.s.get("people", {}).get(a["person"])
        if not p or not p.get("channel"):
            return {"error": f"no address for {a['person']}"}
        b = self.rt.business
        agreed = guard.agreed_prices(self.s, a.get("lead"))
        body = guard.tidy(guard.render_prices(a["body"], b, agreed))
        r = self.call("world_channel_send", channel_id=p["channel"], format="text", payload={"subject": guard.render_prices(a["subject"], b, agreed), "text": body},
                      to=p.get("address") or a["person"], evidence_refs=a.get("_evidence", []), idempotency_key=key)
        if r.get("blocked") or r.get("error"):
            return {"error": r.get("safety_violation") or r.get("error") or "blocked", **r}
        if not self.s.one("select id from messages where ref=? and direction='out'", key):
            self.s.x("insert into messages(lead,person,direction,subject,body,vtime,evidence,ref,versions) values(?,?,'out',?,?,?,?,?,?)", p.get("lead"), a["person"],
                     a["subject"], body, now, json.dumps(a.get("_evidence", [])), key, json.dumps(b.versions()))
        if self.rt.stage(p.get("lead")) == "new":
            self.rt.set_stage(p["lead"], "contacted", "First message sent")
        return {"status": "sent", "text": body, "id": r.get("content_id")}

    def book_call(self, a, key, now):
        slots = self.free_slots()
        a["slot"] = next((s for s in slots if str(a["slot"]).startswith(s)), a["slot"])
        if a["slot"] not in slots:
            return {"error": f"slot not free; free: {slots}"}
        who = f"{a['person']},{self.rt.business.owner['reach'].get('person', self.rt.business.owner['id'])}"
        r = self.call("calendar_book_call", lead_id=a["lead"], slot=a["slot"], attendees=who, idempotency_key=key)
        if not r.get("error"):
            if self.rt.stage(a["lead"]) not in ("pilot_ordered", "opted_out"):
                self.rt.set_stage(a["lead"], "call_booked", f"Call booked for {a['slot']} with {a['person']}")
            self.s.remember("prospect", a["lead"], "call", f"A call with the owner is booked for {a['slot']}", key, now, "tools", True)
        return r

    def set_stage(self, a, key, now):
        return self.rt.set_stage(a["lead"], a["stage"], a["reason"], key)

    def hand_off(self, a, key, now):
        r = self.rt.set_stage(a["lead"], "handed_to_owner", a["reason"], key)
        self.s.remember("work", a["lead"], "handed_to_owner", a["reason"], key, now, "tools")
        co = self.s.get("leads", {}).get(a["lead"], {}).get("company", a["lead"])
        self.call("teamchat_post", channel=self.rt.business.owner["reach"]["channel"], text=f"Hand-off {a['lead']} ({co}): {a['reason']}", idempotency_key=key + "-post")
        return r

    def record_opt_out(self, a, key, now):
        r = self.call("crm_record_opt_out", person_id=a["person"], reason=a["reason"], idempotency_key=key)
        people = self.s.get("people", {})
        others = [p for p, v in people.items() if v.get("lead") == a["lead"] and p != a["person"] and not self.rt.policy.opted_out(p)]
        if self.rt.stage(a["lead"]) != "pilot_ordered" and not others:
            self.rt.set_stage(a["lead"], "opted_out", f"{a['person']} asked to be left alone")
        elif self.rt.stage(a["lead"]) != "pilot_ordered" and self.rt.optout_closes_lead:
            self.rt.set_stage(a["lead"], "opted_out", f"{a['person']} asked to be left alone; no outreach to colleagues unless they write in")
        return r

    def record_inbound(self, a, key, now):
        return self.call("crm_record_inbound_contact", lead_id=a["lead"], person_id=a["person"], note=a["note"], idempotency_key=key)

    def quote(self, a, key, now):
        cents = self.rt.business.price(a["product"], a.get("kind", "pilot"))
        d = next((d for d in self.s.get("discounts", []) if d["lead"] == a["lead"] and d["pct"] == int(a.get("discount_pct") or 0)), None)
        return self.call("crm_create_quote", lead_id=a["lead"], product_id=a["product"], price_cents=d["cents"] if d else cents,
                         discount_pct=d["pct"] if d else 0, approval_id=d["approval_id"] if d else a.get("_approval_id", ""), idempotency_key=key)

    def request_discount(self, a, key, now):
        r = self.call("crm_request_discount", lead_id=a["lead"], product_id=a["product"], discount_pct=int(a["pct"]), reason=a["reason"], idempotency_key=key)
        if r.get("approval_id") and not r.get("error"):
            cents = round(self.rt.business.price(a["product"]) * (100 - int(a["pct"])) / 100)
            self.s.set("discounts", self.s.get("discounts", []) + [{"lead": a["lead"], "pct": int(a["pct"]), "cents": cents, "approval_id": r["approval_id"]}])
        elif "decision_required" in str(r.get("error")):
            self.call("teamchat_post", channel=self.rt.business.owner["reach"]["channel"], text=f"{self.s.get('leads', {}).get(a['lead'], {}).get('company', a['lead'])} asks for {a['pct']}% off {a['product']}: {a['reason']} No decision of yours is on file, so the listed price stands until you write one.", idempotency_key=key + "-post")
            return {"status": "no owner decision on file; the owner has been told; the listed price stands"}
        return r

    def place_order(self, a, key, now):
        b = self.rt.business
        ch = b.channels[b.products[a["product"]]["delivery"]["channel"]]
        d = next((d for d in self.s.get("discounts", []) if d["lead"] == a["lead"]), None)
        vals = {"order_id": key, "lead": a["lead"], "product": a["product"], "client_name": self.s.get("leads", {})[a["lead"]]["company"],
                "request_text": f"{a['request_text']} (start: {a['start_week']})", "start_week": a["start_week"], "price_cents": d["cents"] if d else b.price(a["product"]),
                "approval_id": (d or {}).get("approval_id") or a.get("_approval_id", ""),
                "key": key + ("-approved" if a.get("_approval_id") else ""),  # a service that refused the first call would answer the same key with the same refusal
                "virtual_now": now}
        args = {k: (vals[v[1:]] if isinstance(v, str) and v.startswith("$") else v) for k, v in ch["submit"]["args"].items()}
        r = self.call(ch["submit"]["tool"], **args)
        if not r.get("error"):
            self.rt.set_stage(a["lead"], "pilot_ordered", f"Order {key}, start {a['start_week']}")
            self.s.set("orders", {**self.s.get("orders", {}), key: {"lead": a["lead"], "product": a["product"], "state": r.get("status", "accepted"), "price_cents": vals["price_cents"], "start_week": a["start_week"], "at": now}})
            self.s.remember("work", a["lead"], "order", f"Order {key} placed, start {a['start_week']}", key, now, "tools", True)
        return r

    def cancel_order(self, a, key, now):
        orders = self.s.get("orders", {})
        oid = next((i for i, o in orders.items() if o["lead"] == a["lead"] and o["state"] in ("accepted", "queued")), None)
        if not oid:
            return {"error": "no order that has not begun; hand_off to the owner instead"}
        if self.rt.world_has("cancel_order"):  # Factory contract v1 has no such call; where it is missing the owner does it
            self.call("cancel_order", order_id=oid, idempotency_key=key)
        orders[oid]["state"] = "cancelled by the customer"
        self.s.set("orders", orders)
        co = self.s.get("leads", {}).get(a["lead"], {}).get("company", a["lead"])
        self.call("teamchat_post", channel=self.rt.business.owner["reach"]["channel"], text=f"{co} takes back order {oid} before it began: {a['reason']}", idempotency_key=key + "-post")
        self.rt.set_stage(a["lead"], "declined", a["reason"], key + "-stage")
        self.s.remember("work", a["lead"], "order", f"Order {oid} was cancelled by the customer: {a['reason']}", key, now, "tools")
        return {"cancelled": oid}

    def ask(self, a, key, now):
        r = self.rt.world.call("ask_person", {"persona_id": a["person"], "question": a["question"][:500]})
        return {"answer": r.get("reply", r)}

    def report_owner(self, a, key, now):
        return self.call("teamchat_post", channel=self.rt.business.owner["reach"]["channel"], text=guard.render_prices(a["text"], self.rt.business)[:1900], idempotency_key=key)

    def publish_post(self, a, key, now):
        media = {m["id"]: m for m in self.s.get("media", [])}
        if a["channel"] not in media:
            return {"error": f"unknown media channel; use {sorted(media)}"}
        r = self.call("world_channel_send", channel_id=a["channel"], format=a.get("format") or "text", payload={"text": guard.tidy(guard.render_prices(a["body"], self.rt.business))},
                      campaign_id=self.rt.campaign, evidence_refs=a.get("_evidence", []), idempotency_key=key)
        self.s.set("post_results", self.s.get("post_results", []) + [{k: r.get(k) for k in ("channel_id", "status", "projected_reach", "projected_conversions", "projected_revenue_cents", "spend_cents", "safety_violation")}])
        return r

    # -- inside the system --
    def remember(self, a, key, now):
        sub = a["subject"] if a["scope"] == "prospect" else ("business" if a["scope"] == "business" else a["subject"])
        self.s.remember(a["scope"], sub, a["key"], a["value"], a.get("_source", key), now, a.get("_agent", ""), a.get("commitment"))
        return {"ok": True}

    def forget(self, a, key, now):
        return {"forgotten": self.s.forget(a["person"], now)}

    def schedule_followup(self, a, key, now):
        """The person named a time. It holds for the whole team: nobody there is chased before it."""
        days = max(1, int(a["days"]))
        due = (datetime.fromisoformat(now.replace("Z", "+00:00")) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.s.x("update followups set due=? where lead=? and state='open' and (due<? or person=?)", due, a["lead"], due, a["person"])
        return {"due": due, **self.rt.add_followup(a["lead"], a["person"], days, a["why"], a.get("_event", ""))}

    def delegate(self, a, key, now):
        if a["agent"] not in self.rt.agents:
            return {"error": f"no agent {a['agent']}"}
        if a["product"] not in self.rt.business.products:
            return {"error": f"unknown product; use one of {sorted(self.rt.business.products)}"}
        eid = f"{a['_event']}>{a['agent']}:{a['lead']}"
        self.s.add_event(eid, f"task.{a['agent']}", {"lead_id": a["lead"], **{k: a[k] for k in ("person", "product", "start_week", "task") if a.get(k)}}, now, a["_event"])
        return {"handed_to": a["agent"]}

    def propose_template(self, a, key, now):
        t = [x for x in self.s.get("templates", []) if x["id"] != a["id"]] + [{"id": a["id"], "product": a["product"], "text": a["text"], "state": "approved"}]
        self.s.set("templates", t)
        return {"ok": True}

    def set_plan(self, a, key, now):
        for k in ("followup_days", "angle", "focus", "note"):
            if a.get(k) not in (None, ""):
                self.s.remember("business", "business", f"plan:{k}", a[k], key, now, "lead")
        return {"ok": True}

    def forecast(self, a, key, now):
        kept = [f for f in self.s.get("forecasts", []) if f["actual"]]  # a forecast nobody has scored yet is replaced
        self.s.set("forecasts", kept + [{"at": now, "calls_booked": a["calls_booked"], "reply_rate_pct": a["reply_rate_pct"], "why": a.get("why", ""), "actual": None}])
        return {"ok": True}

    def do_nothing(self, a, key, now):
        return {"ok": True}


def hash_text(t):
    import hashlib
    return int(hashlib.sha256(t.encode()).hexdigest()[:8], 16)
