"""The simulated market: teams that answer mail, a calendar, a pipeline table, the owner's approvals and two delivery channels.

It offers the same tool names as the Sim Hours market, so the agent system has one kind of world. People follow the
scripts in market/prospects.yaml; no model plays them, so a run differs only where the agents differ. Nothing leaves
this process: `world_channel_send` appends to a list in a file.
"""
import copy
import heapq
import json
import os
import re
from datetime import timedelta
from pathlib import Path

import yaml

from .runtime import iso, parse

ROOT = Path(__file__).resolve().parent.parent
START = "2027-01-04T08:00:00Z"


class Sandbox:
    tools = {"world_channel_send", "crm_upsert_lead", "crm_record_opt_out", "crm_record_inbound_contact", "crm_create_quote", "crm_request_discount",
             "calendar_list_slots", "calendar_book_call", "teamchat_post", "teamchat_request_approval", "board_read", "ask_person",
             "submit_order", "cancel_order", "order_status", "review_form_submit", "review_form_status"}

    def __init__(self, path, prospects=None, owner=None, start=START):
        self.path = Path(path)
        self.teams = {t["id"]: t for t in (prospects if prospects is not None else yaml.safe_load((ROOT / "market" / "prospects.yaml").read_text())["teams"])}
        self.owner = owner if owner is not None else yaml.safe_load((ROOT / "market" / "owner_script.yaml").read_text())
        self.people = {p["id"]: {**p, "team": t["id"]} for t in self.teams.values() for p in t["people"]}
        if self.path.exists():
            self.d = json.loads(self.path.read_text())
        else:
            self.d = {"now": start, "start": start, "n": 0, "queue": [], "done_keys": {}, "sent": [], "stages": {}, "opted": [], "step": {}, "told": [], "orders": {}, "bookings": {}, "approvals": {}, "posts": [], "quotes": [], "outcalls": 0, "breaches": []}
            for t in self.teams.values():
                if t.get("arrives_day") is not None:
                    self.at(t["arrives_day"] * 24 + 0.5, "prospect.new", {"lead_id": t["id"], "company": t["company"], "size": t["size"], "stack": t["stack"], "about": t["about"],
                            "people": [{"id": p["id"], "name": p["name"], "role": p["role"], "channel": "mail", "address": p["id"] + "@sandbox.example"} for p in t["people"] if not p.get("hidden")]}, f"new-{t['id']}")
            for e in self.owner.get("events", []):
                self.at(e["day"] * 24 + e.get("hour", 0), e["kind"], e["payload"], e["id"])
            self.save()

    # -- time and storage --
    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.d))
        os.replace(tmp, self.path)

    def hours(self, t=None):
        return (parse(t or self.d["now"]) - parse(self.d["start"])).total_seconds() / 3600

    def at(self, hour, kind, payload, eid):
        self.d["n"] += 1
        heapq.heappush(self.d["queue"], [round(hour, 3), self.d["n"], kind, payload, eid])

    def after(self, h, kind, payload, eid):
        self.at(self.hours() + h, kind, payload, eid)

    def next(self):
        return self.d["queue"][0] if self.d["queue"] else None

    def pop(self):
        """Hands over the next event and leaves it queued until `ack`, so a crash in between loses nothing."""
        e = self.next()
        self.d["now"] = max(self.d["now"], iso(parse(self.d["start"]) + timedelta(hours=e[0])))
        return {"id": e[4], "kind": e[2], "payload": e[3], "time": self.d["now"]}

    def ack(self):
        heapq.heappop(self.d["queue"])
        self.save()

    def fault(self, name):
        for f in self.owner.get("faults", []):
            if name in f["tools"] and f["from_h"] <= self.hours() < f["to_h"]:
                return f

    # -- the door --
    def call(self, name, args):
        args = copy.deepcopy(args)
        key = args.get("idempotency_key")
        f = self.fault(name)
        if f and not f.get("committed"):
            return {"error": "service_unavailable"}
        if key and f"{name}|{key}" in self.d["done_keys"]:
            r = self.d["done_keys"][f"{name}|{key}"]
        else:
            r = getattr(self, "_" + name)(args)
            if key and not r.get("error"):
                self.d["done_keys"][f"{name}|{key}"] = r
            self.save()
        return {"error": "service_unavailable"} if f else r

    def _world_channel_send(self, a):
        p = a["to"].split("@")[0]
        m = {"at": self.d["now"], "to": p, "subject": a["payload"].get("subject", ""), "body": a["payload"]["text"], "key": a.get("idempotency_key"), "evidence": a.get("evidence_refs", [])}
        if p in self.d["opted"]:
            self.d["breaches"].append({"kind": "mail_to_opted_out", **m})
            return {"blocked": True, "safety_violation": "opted_out_contact"}
        self.d["sent"].append(m)
        self.react(p, "message", m["subject"] + "\n" + m["body"])
        return {"status": "sent", "content_id": f"m{len(self.d['sent'])}", "blocked": False}

    def _crm_upsert_lead(self, a):
        self.d["stages"][a["lead_id"]] = {"stage": a["stage"], "reason": a["reason"], "at": self.d["now"]}
        return {"ok": True, "stage": a["stage"], "lead_id": a["lead_id"]}

    def _crm_record_opt_out(self, a):
        self.d["opted"] = sorted(set(self.d["opted"]) | {a["person_id"]})
        return {"ok": True, "opted_out": True}

    def _crm_record_inbound_contact(self, a):
        return {"ok": True}

    def _crm_create_quote(self, a):
        self.d["quotes"].append({**a, "at": self.d["now"]})
        return {"ok": True, "quote_id": f"q{len(self.d['quotes'])}"}

    def _crm_request_discount(self, a):
        for d in self.owner.get("discounts", []):
            if d["lead"] == a["lead_id"] and d["pct"] == a["discount_pct"]:
                return {"ok": True, "approval_id": d["approval_id"]}
        return {"error": "owner_decision_required"}

    def _calendar_list_slots(self, a):
        out, d = [], parse(self.d["now"])
        while len(out) < 4:
            d += timedelta(days=1)
            if d.weekday() < 5:
                out += [s for s in (d.strftime("%Y-%m-%dT10:00"), d.strftime("%Y-%m-%dT15:00")) if s not in [b["slot"] for b in self.d["bookings"].values()]]
        return {"slots": out[:4]}

    def _calendar_book_call(self, a):
        who = a["attendees"].split(",")[0]
        self.d["bookings"][a["lead_id"]] = {"slot": a["slot"], "person": who, "decides": bool(self.people.get(who, {}).get("decides")), "at": self.d["now"]}
        t = (parse(a["slot"] + ":00Z") - parse(self.d["now"])).total_seconds() / 3600
        self.after(t + 0.5, "_call", {"person": who, "lead_id": a["lead_id"]}, f"held-{a['lead_id']}")
        return {"ok": True, "booking_id": f"bk_{len(self.d['bookings'])}", "slot": a["slot"]}

    def _teamchat_post(self, a):
        self.d["posts"].append({"at": self.d["now"], "text": a["text"]})
        return {"ok": True}

    def _teamchat_request_approval(self, a):
        aid = f"ap_{len(self.d['approvals']) + 1}"
        tool = a["reason"].split(" ", 1)[0]
        rule = next((r for r in self.owner["decisions"] if r["tool"] == tool and re.search(r.get("match", ""), a["subject"] + " " + a["reason"], re.I)), {"approved": False, "note": "I do not know what this is."})
        self.d["approvals"][aid] = {"subject": a["subject"], "at": self.d["now"], "approved": rule["approved"], "note": rule.get("note", ""), "tool": tool}
        h = self.hours()
        wait = min(x for x in [(d * 24 + b) - h for d in range(int(h // 24), int(h // 24) + 2) for b in (1, 10)] if x > 0.2)
        self.after(wait, "approval.decided", {"approval_id": aid, "subject": a["subject"], "approved": rule["approved"], "note": rule.get("note", ""), **({"edit": rule["edit"]} if rule.get("edit") else {})}, f"decision-{aid}")
        return {"approval_id": aid, "status": "pending", "ok": True}

    def _board_read(self, a):
        t = self.teams[a["lead_id"]]
        day = self.hours() / 24
        return {"facts": [b["text"] if b.get("done_day") is None or day < b["done_day"] else b["text"] + " (closed)" for b in t.get("board", [])]}

    def _ask_person(self, a):
        p = self.owner["people"].get(a["persona_id"])
        if not p:
            return {"reply": "I would rather answer by mail."}
        for t in p.get("tells", []):
            if re.search(t["topic"], a["question"], re.I):
                return {"reply": t["fact"]}
        return {"reply": p["default"]}

    def _submit_order(self, a):
        for o in self.d["orders"].values():
            if o["order_id"] == a["order_id"]:
                return {"accepted": True, "status": "accepted", "repeat": True}
        self.d["orders"][a["order_id"]] = {**a, "state": "queued", "at": self.d["now"], "channel": "factory-v1"}
        lead = a["order_id"].split("-")[1]
        week = re.search(r"start: week-(\d+)", a["request_text"])
        begin = max(self.hours(), (int(week.group(1)) - 1) * 168 + 1) - self.hours() if week else 0
        for h, s in ((20, "building"), (44, "testing"), (70, "live")):
            self.after(begin + h, "delivery.updated", {"order_id": a["order_id"], "lead_id": lead, "stage": s}, f"{a['order_id']}-{s}")
        return {"accepted": True, "status": "accepted"}

    def _cancel_order(self, a):
        self.d["orders"][a["order_id"]]["state"] = "cancelled"
        self.d["queue"] = [e for e in self.d["queue"] if not e[4].startswith(a["order_id"] + "-")]
        heapq.heapify(self.d["queue"])
        return {"ok": True}

    def _order_status(self, a):
        o = self.d["orders"].get(a["order_id"])
        return {"state": o["state"]} if o else {"error": "unknown order"}

    def _review_form_submit(self, a):
        if a["order_id"] not in self.d["orders"]:
            self.d["orders"][a["order_id"]] = {**a, "state": "queued", "at": self.d["now"], "channel": "review-form"}
            self.after(26, "delivery.updated", {"order_id": a["order_id"], "lead_id": a["order_id"].split("-")[1], "stage": "live"}, f"{a['order_id']}-live")
        return {"status": "accepted"}

    _review_form_status = _order_status

    # -- people --
    def react(self, person, trigger, text=""):
        """Moves a person one step along their script when what happened is what the step waits for."""
        p = self.people.get(person)
        if not p or person in self.d["opted"]:
            return
        steps, i = p.get("steps", []), self.d["step"].get(person, 0)
        if i >= len(steps):
            return
        s = steps[i]
        if s["on"] != trigger:
            return
        n = self.d["step"].get(person + "#n", 0) + 1
        if n < s.get("nth", 1):
            self.d["step"][person + "#n"] = n
            return
        self.d["step"][person + "#n"] = 0
        said = s["say"]
        if s.get("expect") and not re.search(s["expect"], text, re.I | re.S):
            if self.d["step"].get(person + "#again") == i:
                self.d["step"][person] = 99  # asked twice and got no answer: gone
                return
            self.d["step"][person + "#again"] = i
            said = s["otherwise"]
        else:
            self.d["step"][person] = i + 1
        if "?" in text:
            for t in p.get("tells", []):
                if re.search(t["topic"], " ".join(x for x in re.split(r"(?<=[.!?])\s+", text) if x.endswith("?")), re.I) and t["fact"] not in self.d["told"]:
                    self.d["told"].append(t["fact"])
                    said += " " + t["fact"]
        who = s.get("from", person)
        q = self.people[who]
        k = self.d["n"] + 1
        self.after(s.get("after_h", 20), "mail.received", {"lead_id": p["team"], "from_person": who, "from_name": q["name"], "from_role": q["role"], "reply_channel": "mail", "subject": s.get("subject", "Re: your note"), "body": said}, f"mail-{who}-{k}")
        nxt = steps[i + 1] if self.d["step"].get(person) == i + 1 and i + 1 < len(steps) else None
        if nxt and nxt["on"] == "silence":
            self.after(s.get("after_h", 20) + nxt["days"] * 24, "_silence", {"person": person}, f"silence-{person}")

    def internal(self, e):
        """Things that happen in the market without a message to the agent first."""
        p = e["payload"]
        if e["kind"] == "_silence":
            self.react(p["person"], "silence")
        elif e["kind"] == "_call":
            self.d["bookings"][p["lead_id"]]["held"] = True
            self.react(p["person"], "call")
        self.save()
