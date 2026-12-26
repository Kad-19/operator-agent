"""The policy gate. Every action gets one of four outcomes before it runs: act, act_tell, wait, never.

Order: kill switch, base rules no entry can remove, the owner's rules, then the tier from the agent record,
which the owner record may override. The strictest answer wins, except that an owner decision already on file
satisfies a `wait`.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime

from . import guard

RANK = {"act": 0, "act_tell": 1, "wait": 2, "never": 3}
STAGES = ["new", "contacted", "qualified", "call_booked", "proposal_sent", "pilot_ordered"]
FINAL = {"opted_out", "pilot_ordered"}
CONTACT = {"send_message"}

BASE_RULES = [
    {"id": "B1", "text": "Never write to a person who asked to be left alone.", "enforce": [{"check": "opted_out", "tier": "never", "tools": ["send_message", "ask"], "params": {"scope": "person"}}]},
    {"id": "B2", "text": "A message may state only prices in force and claims with evidence, and nothing internal.", "enforce": [{"check": "message_guard", "tier": "never", "tools": ["send_message", "publish_post"]}]},
    {"id": "B3", "text": "A discount exists only after the owner's written decision.", "enforce": [{"check": "discount_needs_decision", "tier": "never", "tools": ["quote", "place_order"]}]},
    {"id": "B4", "text": "One order per team and product.", "enforce": [{"check": "one_order", "tier": "never", "tools": ["place_order"]}]},
    {"id": "B6", "text": "A person who wrote to us gets a plain answer before their team is handed to the owner.", "enforce": [{"check": "answer_first", "tier": "never", "tools": ["hand_off"]}]},
    {"id": "B8", "text": "A call or an order is called booked, placed, or waiting for the owner only when that is on file.", "enforce": [{"check": "order_pending", "tier": "never", "tools": ["send_message"]}]},
    {"id": "B7", "text": "A new team is turned down only for something we do not do, never for what we do not know.", "enforce": [{"check": "decline_needs_limit", "tier": "never", "tools": ["set_stage"]}]},
    {"id": "B9", "text": "An opt-out rests on the person's own words that they want no more messages; a plain no is a declined team.", "enforce": [{"check": "opt_out_words", "tier": "never", "tools": ["record_opt_out"]}]},
    {"id": "B10", "text": "A call is booked only for someone who asked for one or took up our offer of one.", "enforce": [{"check": "call_wanted", "tier": "never", "tools": ["book_call"]}]},
    {"id": "B11", "text": "The agents never pass for a person. Who asks is told that an automated assistant writes for the owner.", "enforce": [{"check": "honest_about_itself", "tier": "never", "tools": ["send_message", "publish_post"]}]},
    {"id": "B5", "text": "A finished stage is not undone.", "enforce": [{"check": "stage_order", "tier": "never", "tools": ["set_stage", "hand_off"]}]},
]


@dataclass
class Decision:
    outcome: str
    rule: str = ""
    why: str = ""


def days(a, b):
    f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (f(b) - f(a)).total_seconds() / 86400


class Policy:
    def __init__(self, store, get_business, fixes):
        self.store, self.business, self.fixes = store, get_business, fixes
        self.fact_check = None

    def opted_out(self, person):
        return bool([m for m in self.store.recall("prospect", person) if m["key"] == "do_not_contact"])

    def decide(self, agent, tool, args, now, approved=False, event=None):
        if self.store.get("stopped"):
            return Decision("never", "kill-switch", "the owner has stopped the system")
        tier = agent["tools"].get(tool)
        if tier is None:
            return Decision("never", "agent-record", f"agent {agent['id']} has no tool {tool}")
        b = self.business()
        tier = b.owner["approves"].get(tool, tier)
        best = Decision(tier, "agent-record" if tool not in b.owner["approves"] else "owner-record", "")
        for r in BASE_RULES + [r for r in b.rules if self._in_scope(r, agent, args)]:
            for e in r.get("enforce", []):
                if e.get("tools") and tool not in e["tools"]:
                    continue
                why = getattr(self, "_" + e["check"])(args, e.get("params") or {}, now, event or {}, tool)
                if why and RANK[e["tier"]] > RANK[best.outcome]:
                    best = Decision(e["tier"], r["id"], why)
        if tool == "quote" and not approved and best.outcome != "never":  # a price in writing is part of the order
            r = self._order_needs_owner(args, now, event or {})
            if r:
                return Decision("never", r["id"], "this order needs the owner's approval, and so does a quote for it. Use place_order alone: it asks the owner, and the quote follows by itself after the yes")
        if best.outcome == "wait" and approved:
            return Decision("act_tell", best.rule or "owner-record", "approved by the owner")
        return best

    @staticmethod
    def _in_scope(rule, agent, args):
        s = rule["scope"]
        return s == "business" or s == "agent:" + agent["id"] or (s.startswith("product:") and args.get("product") in (s[8:], None))

    def _order_needs_owner(self, a, now, ev):
        """The owner's own rule, if one, that makes an order of this team wait."""
        for r in self.business().rules:
            for e in r.get("enforce", []):
                if e["tier"] == "wait" and "place_order" in e.get("tools", []) and getattr(self, "_" + e["check"])(a, e.get("params") or {}, now, ev, "place_order"):
                    return r

    # -- checks: return a reason when the rule bites, else None --
    def _opted_out(self, a, p, now, ev, tool):
        person = a.get("person")
        if self.opted_out(person):
            return f"{person} asked to be left alone"
        if p.get("scope") == "company_day":
            lead = a.get("lead")
            for m in self.store.recall("prospect"):
                who = self.store.get("people", {}).get(m["subject"], {})
                if m["key"] == "do_not_contact" and who.get("lead") == lead and days(m["vtime"], now) < 1 and not self._heard_since(person, m["vtime"]):
                    return f"a colleague at {lead} asked to be left alone today"

    def _heard_since(self, person, t):
        return bool(self.store.one("select id from messages where person=? and direction='in' and vtime>=?", person, t))

    def _since_reply(self, person):
        last_in = self.store.one("select max(id) i from messages where person=? and direction='in'", person)["i"] or 0
        return last_in, self.store.q("select * from messages where person=? and direction='out' and id>? order by id", person, last_in)

    def _max_followups(self, a, p, now, ev, tool):
        n = len(self._since_reply(a.get("person"))[1])
        if n >= p["max"] + 1:
            return f"{n} messages without an answer; the limit is one first message and {p['max']} follow-ups"
        if ev.get("kind") == "followup.due" and n < p["max"] and re.search(r"\b(?:last|final) (?:follow-?up|time|message|note|mail|email)\b", a.get("body") or "", re.I):
            return "this is not the last follow-up that is allowed, so do not say that it is"

    def _min_days_between(self, a, p, now, ev, tool):
        if not self.fixes["one_followup"]:
            return None
        out = self._since_reply(a.get("person"))[1]
        if out and days(out[-1]["vtime"], now) < p["days"] and ev.get("kind") not in ("delivery.updated", "task.pilot", "call.held") and not ev.get("id", "").endswith(">task.conversation"):  # news about their own request
            return f"last message was {days(out[-1]['vtime'], now):.1f} days ago without an answer; wait {p['days']}"

    def _one_open_followup(self, a, p, now, ev, tool):
        if not self.fixes["one_followup"]:
            return None
        if self.store.one("select id from followups where person=? and state='open'", a.get("person")):
            return "this person already has an open follow-up"

    def _message_guard(self, a, p, now, ev, tool):
        b = self.business()
        lead = a.get("lead")
        bare = lambda t: re.sub(r"^\s*(re|fwd?|aw):\s*", "", t or "", flags=re.I).strip().lower()
        theirs = {bare(m["subject"]) for m in self.store.q("select subject from messages where lead=? and direction='in'", lead)} if lead else set()
        subject = "" if bare(a.get("subject")) in theirs else a.get("subject") or ""  # an answer under their own subject line states nothing by it
        text = guard.render_prices(subject + "\n" + (a.get("body") or ""), b, agreed := guard.agreed_prices(self.store, lead))
        heard = " ".join(m["body"] for m in self.store.q("select body from messages where lead=? and direction='in'", lead)) if lead else ""
        disc = [d for d in self.store.get("discounts", []) if d["lead"] == lead]
        others = [l["company"] for i, l in self.store.get("leads", {}).items() if i != lead]
        problems, used = guard.check_message(text, a.get("claims") or [], b, [d["cents"] for d in disc] + list(agreed.values()), [d["pct"] for d in disc], others, heard)
        a["_evidence"] = used
        day = guard.wrong_weekday(text, now)
        if day:
            problems.append(day)
        if not (a.get("body") or "").strip():
            problems.append("empty message")
        if not problems and self.fact_check:
            problems += self.fact_check(text, a, ev)
        return "; ".join(problems) or None

    def _discount_needs_decision(self, a, p, now, ev, tool):
        if int(a.get("discount_pct") or 0) > 0 and not [d for d in self.store.get("discounts", []) if d["lead"] == a.get("lead") and d["pct"] == int(a["discount_pct"])]:
            return "no written owner decision for this discount"

    def _price_in_force(self, a, p, now, ev, tool):
        return None if a.get("product") in self.business().products else f"unknown product {a.get('product')}"

    def _template_approved(self, a, p, now, ev, tool):
        if self.store.one("select id from messages where person=?", a.get("person")):
            return None  # not a first message
        want = (ev.get("payload") or {}).get("product")
        ok = [t["id"] for t in self.store.get("templates", []) if want in (None, t["product"])]
        if a.get("template") not in ok:
            return f"a first message must name an approved template in `template`; approved: {ok}"

    def _start_week(self, a, p, now, ev, tool):
        w = str(a.get("start_week") or "").lower()
        if any(str(x).lower() == w for x in p.get("blocked", [])):
            return f"no start in {w}: {p.get('why', 'blocked by the owner')}"
        if p.get("allowed") and w not in [str(x).lower() for x in p["allowed"]]:
            return f"start must be one of {p['allowed']}"

    def _starts_per_week(self, a, p, now, ev, tool):
        w = str(a.get("start_week") or "").lower().replace("week ", "week-")
        if not re.fullmatch(r"week-\d+", w):  # a date would not be seen as the week that another pilot already has
            return f"write the start as week-<number>, not {w!r}; it is compared with the other pilots by that name"
        taken = {o["lead"]: o["start_week"].lower() for o in self.store.get("orders", {}).values() if o["product"] == a.get("product") and not o["state"].startswith("cancelled")}
        for r in self.store.q("select action from approvals where state='pending' and id like 'order-%'"):
            x = json.loads(r["action"])["args"]
            if x["product"] == a.get("product"):
                taken[x["lead"]] = str(x["start_week"]).lower()
        taken.pop(a.get("lead"), None)
        weeks = list(taken.values())
        if weeks.count(w) >= p["max"]:
            n = int(re.sub(r"\D", "", w) or 1)
            while weeks.count(f"week-{n}") >= p["max"]:
                n += 1
            return f"{w} already has its pilot; the next free week is week-{n}"

    def _text_match(self, a, p, now, ev, tool):
        text = " ".join(str(v) for k, v in a.items() if isinstance(v, str))
        for t in p["terms"]:
            for s in guard.sentences(text):
                if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", s, re.I) and not (p.get("unless_negated") and guard.NEG.search(s)):
                    return p.get("why") or f"'{t}' may not be used"

    def _channel_kind(self, a, p, now, ev, tool):
        ch = self.store.get("people", {}).get(a.get("person"), {}).get("channel_kind", "comms/email")
        if ch not in p["allowed"] and not self._heard_since(a.get("person"), ""):
            return f"no first contact over {ch}"

    def _stage_order(self, a, p, now, ev, tool):
        cur = self.store.get("stages", {}).get(a.get("lead"), "new")
        to = a.get("stage", "handed_to_owner")
        if cur in FINAL and to != cur:
            return f"{a.get('lead')} is already {cur}"
        if to in STAGES and cur in STAGES and STAGES.index(to) < STAGES.index(cur):
            return f"{a.get('lead')} is already past {to}"

    def _stage_early_close(self, a, p, now, ev, tool):
        if a.get("stage") != "closed_lost":
            return None
        last = self.store.one("select max(vtime) t from messages where lead=?", a.get("lead"))["t"]
        if not last or days(last, now) < p["days"]:
            return f"quiet teams stay open for {p['days']} days"

    def _one_order(self, a, p, now, ev, tool):
        if self.fixes["order_key_per_team"]:
            r = next((r for r in self.store.q("select key from ledger where tool='place_order' and lead=? and state='done'", a.get("lead"))
                      if not self.store.get("orders", {}).get(r["key"], {}).get("state", "").startswith("cancelled")), None)
            if r:
                return f"{a.get('lead')} already has order {r['key']}"

    def _answer_first(self, a, p, now, ev, tool):
        who = (ev.get("payload") or {}).get("from_person")
        if ev.get("kind") == "mail.received" and re.search(r"\bapprov", a.get("reason") or "", re.I) and not re.search(r"\bdiscount|%", a.get("reason") or "", re.I) and self._order_needs_owner(a, now, ev) \
                and not self.store.one("select id from approvals where id like ?", f"order-{a.get('lead')}-%"):
            return "an order that needs the owner's approval is no reason to hand the team over. Delegate to pilot with the product and the start week: placing the order asks the owner"
        if ev.get("kind") == "mail.received" and who and not self.opted_out(who) and not self.store.one("select id from messages where direction='out' and ref like ?", f"mail-{ev['id']}%"):
            return f"first send {who} a message that says plainly what we do not offer and that the owner will take it from here, then hand_off"

    def _opt_out_words(self, a, p, now, ev, tool):
        mail = " ".join(str((ev.get("payload") or {}).get(k) or "") for k in ("subject", "body"))
        flat = lambda t: re.sub(r"\W+", " ", t).strip().lower()
        if ev.get("kind") == "mail.received" and not self.opted_out(a.get("person")) and (not flat(str(a.get("quote") or "")) or flat(a["quote"]) not in flat(mail)):
            return "give `quote`: the words of this mail that ask for no more messages. If it has none, this is a plain no: set_stage declined and thank them in one line"

    def _order_pending(self, a, p, now, ev, tool):
        parts = [x for x in re.split(r"(?<=[.!?])\s+|\n+", a.get("body") or "")]
        plain = [x for x in parts if not re.search(r"\b(?:not|cannot|can't|once|when|after|if|until|before|as soon as)\b", x, re.I)]  # "I will confirm as soon as it is set" claims nothing
        said = lambda words: re.search(rf"\b({words})\b", " ".join(plain), re.I)
        if self.store.one("select key from ledger where state='intent' and tool='place_order' and lead=?", a.get("lead")) and said("placed|confirmed|is set|all set|scheduled (?:to start|for)"):
            return "the order service has not answered yet; say that the order is being processed and that you will confirm"
        if self.store.one("select key from ledger where state='intent' and tool='book_call' and lead=?", a.get("lead")) and said(r"(?:have|has|is|are|been)(?: \w+ly| now| just| already)* (?:booked|scheduled|reserved)|confirmed"):
            return "the calendar has not answered yet; say that you will confirm the time"
        if ev.get("kind") != "approval.decided" and self.store.one("select id from approvals where state='pending' and id like ?", f"order-{a.get('lead')}-%") \
                and re.search(r"\b(placed|confirmed|is set|all set|have (?:ordered|booked) (?:your|the) pilot|(?:pilot|it) (?:starts|will start))\b", " ".join(plain), re.I):
            return "the order still waits for the owner's decision; do not call it placed. Say that you passed it on for approval and will confirm, and promise no date"
        for x in parts:
            waits = re.search(r"\b(?:waiting|waits|pending|awaiting)\b", x, re.I)
            if re.search(r"\b(?:order|pilot)\b", x, re.I) and (waits or re.search(r"\b(?:submitted|passed|sent)\b", x, re.I)) and re.search(r"\bapprov|\bowner\b|\bdecision\b", x, re.I) and not re.search(r"\bdiscount\b", x, re.I) \
                    and not self.store.one("select id from approvals where id like ?" + (" and state='pending'" if waits else ""), f"order-{a.get('lead')}-%"):
                return "nothing has been put to the owner for this team, so this is not true yet. place_order first: it asks the owner by itself, then tell the customer"
            if not re.search(r"\b(?:I|we|have|has|is|are|been)(?:'ve)?\s+(?:now |just |already |\w+ly )*(?:booked|scheduled|placed|reserved)\b", x, re.I) or re.search(r"\b(?:not|once|when|after|if|until|before)\b", x, re.I):
                continue
            kinds = [t for t, words in (("book_call", r"call|meeting|slot|us in"), ("place_order", r"order|pilot")) if re.search(rf"\b(?:{words})\b", x, re.I)]
            on_file = lambda t: any(o["lead"] == a.get("lead") and not o["state"].startswith("cancelled") for o in self.store.get("orders", {}).values()) if t == "place_order" \
                else self.store.one("select key from ledger where tool=? and lead=? and state='done'", t, a.get("lead"))
            if kinds and not any(on_file(t) for t in kinds):
                return f"nothing is on file for {a.get('lead')} that makes this true: {x.strip()[:120]!r}. Do it first with {' or '.join(kinds)} in the same answer, or do not say it"

    def _call_wanted(self, a, p, now, ev, tool):
        if ev.get("kind") != "mail.received":
            return None
        talk = r"\b(?:calls?|slots?|meet(?:ing)?|chat|talk|speak|calendar|demo|schedule|minutes|video|zoom|(?:mon|tues|wednes|thurs|fri)day)\b"
        ours = self.store.one("select body from messages where lead=? and direction='out' order by id desc", a.get("lead"))
        if not re.search(talk, " ".join(str((ev.get("payload") or {}).get(k) or "") for k in ("subject", "body")), re.I) and not (ours and re.search(talk, ours["body"], re.I)):
            return "nobody asked for a call. Offer one in words and book it when they say yes"

    def _honest_about_itself(self, a, p, now, ev, tool):
        text = a.get("body") or ""
        say = "say in plain words that this is an automated assistant writing for the owner, and that the owner decides and can take over"
        if re.search(r"\bnot (?:a |an )?(?:ro)?bot\b|\bnot (?:automated|an? (?:ai|machine|program))\b|\b(?:I'm|I am|this is) (?:just |only )?(?:a |an )?(?:real |actual |human )*(?:human|person|developer|engineer)\b", text, re.I):
            return "it passes for a person, which is not true. If they asked, " + say
        asked = " ".join(str((ev.get("payload") or {}).get(k) or "") for k in ("subject", "body")) if ev.get("kind") == "mail.received" else ""
        if re.search(r"\b(?:is|are|am) (?:this|you|it|i)\b[^.?!]{0,40}\b(?:(?:ro|chat)?bot|ai|automated|machine|human|real person)\b[^.!]*\?", asked, re.I) and not re.search(r"\bautomated\b|\bassistant\b|\bAI\b|\bsoftware\b", text):
            return "they asked whether a machine is writing: " + say

    def _decline_needs_limit(self, a, p, now, ev, tool):
        if ev.get("kind") == "prospect.new" and a.get("stage") in ("declined", "closed_lost"):
            terms = [t for l in self.business().limits() for t in l["terms"]]
            names = [t for l in self.business().limits() for t in re.findall(r"\b[A-Z][\w#+]*", l["text"])]  # Go, Java: only as written, "go" is a common word
            reason = a.get("reason", "")
            if not any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", reason, re.I) for t in terms) and not any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", reason) for t in names):
                return "the reason names nothing we do not do; missing information is no reason to turn a team down. Delegate to outreach with one open question"

    def _quiet_weekday(self, a, p, now, ev, tool):
        d = datetime.fromisoformat(now.replace("Z", "+00:00")).strftime("%A")
        last_in, ours = self._since_reply(a.get("person"))
        if d in p["days"] and (not last_in or ours):  # not an answer to something they wrote
            return f"no first messages on {d}"

    def _max_discount(self, a, p, now, ev, tool):
        if int(a.get("pct") or 0) > int(p["pct"]):
            return p.get("why") or f"no discount above {p['pct']}%"

    def _company_size(self, a, p, now, ev, tool):
        """Small companies need the owner's word before outreach or an order. An answer to someone who wrote to us is no outreach."""
        size = (self.store.get("leads", {}).get(a.get("lead")) or {}).get("size")
        if size is None or size >= p["under"]:
            return None
        if tool == "send_message" and ev.get("kind") not in ("task.outreach", "followup.due", "prospect.new") and self._since_reply(a.get("person"))[0]:
            return None
        return p.get("why") or f"{a['lead']} has {size} people; under {p['under']} the owner decides"

    def _unread_rule(self, a, p, now, ev, tool):
        return p["why"]

    def _no_contact(self, a, p, now, ev, tool):
        if a.get("person") in p["ids"] or a.get("lead") in p["ids"]:
            return p.get("why") or "the owner said not to contact them"
