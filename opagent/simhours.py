"""Sim Hours adapter: the operator@1.0.0 front door over the relay, and the market's tools as this system's world.

`start_session` reads the owner's pages into the same registries the rest of the system uses, asks the people the brief
points to for rules it leaves out, and only then accepts. Everything after that is the ordinary runtime.
"""
import argparse
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from . import __version__
from .models import Models
from .registry import ROOT, Business, RegistryError, load_agents, validate
from .runtime import Runtime, iso, parse

BASE = "https://simhours.10academy.org"


def mcp(url, token, method, params, timeout=60, tries=3):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(url, body, {"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                                     "Accept": "application/json, text/event-stream", "User-Agent": "operator-agent"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read())
            if "error" in d:
                return {"error": d["error"].get("message", "rpc error")}
            return d["result"]
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429:
                return {"error": f"http {e.code}: {e.read()[:200].decode('utf-8', 'replace')}"}
            if i == tries - 1:
                return {"error": "service_unavailable", "detail": type(e).__name__}
            time.sleep(1 + 2 * i)


def tool(url, token, name, args, **kw):
    r = mcp(url, token, "tools/call", {"name": name, "arguments": args}, **kw)
    if "structuredContent" in r:
        return r["structuredContent"]
    try:
        return json.loads(r["content"][0]["text"])
    except (KeyError, IndexError, json.JSONDecodeError):
        return r


class SimHoursWorld:
    def __init__(self, url, token, log):
        self.url, self.token, self.log = url, token, Path(log)
        self.one = threading.Lock()  # a run takes one call at a time; parallel calls hung a practice run on 25 December
        listed = mcp(url, token, "tools/list", {}).get("tools", [])
        self.log.with_name("tools.json").write_text(json.dumps(listed, indent=1))
        self.tools = {t["name"] for t in listed}

    def call(self, name, args):
        if name not in self.tools:
            return {"error": f"this market has no {name}"}
        with self.one:
            t = time.time()
            r = tool(self.url, self.token, name, args, timeout=25)
        out = r
        if isinstance(r, dict) and "data" in r and "ok" in r:
            d = r["data"]
            out = (d.get("response", d) if isinstance(d, dict) else d) if r["ok"] else {"error": json.dumps(r.get("error"))[:300]}
            if isinstance(d, dict) and d.get("status") == "unavailable":
                out = {"error": "service_unavailable"}
        with open(self.log, "a") as f:
            f.write(json.dumps({"wall": time.strftime("%H:%M:%S", time.gmtime()), "s": round(time.time() - t, 1), "tool": name, "args": args, "out": out if name != "view" else "..."}) + "\n")
        return out


# What an owner's written rules tend to leave out. General sales questions, not taken from any market. An answer takes
# about 20 seconds, so several topics share one question.
OWNER_ASKS = [
    "Which rules are not in the written brief? Discounts: who approves, the highest percentage, any floor price. Pilot starts: weeks that are blocked, how many at the same time.",
    "Are there people or companies we must not contact or must handle in a special way, and what may we not promise on security, compliance or references?",
]
PROSPECT_ASK = "What do you need before you could say yes: any hard requirement, budget, start date, and who else decides?"


def pages_to_business(pages, view, channels, models, trace):
    text = "\n\n".join(f"## {k}\n{v}" for k, v in pages.items())
    evidence = [{"id": m.group(1), "claim": re.split(r"\s*NOTE:", m.group(2))[0].strip(), "file": m.group(1)}
                for m in re.finditer(r"^\s*-\s*(ev-[a-z0-9-]+):\s*(.+)$", text, re.M)]
    rules = [{"id": m.group(1), "text": m.group(2).strip(), "owner": "owner", "scope": "business", "since": "start", "source": "written rules"}
             for m in re.finditer(r"^\s*(R\d+)\.\s*(.+)$", text, re.M)]
    nums = {int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", text) if x.strip(",")}

    def check(o):
        if len((o.get("company") or "").strip()) < 3:
            raise ValueError("company is missing: it is the seller named in the pages")
        if not o.get("products"):
            raise ValueError("no products")
        for p in o["products"]:
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", p["id"]) or p["id"] not in text:
                raise ValueError(f"product id {p['id']} is not in the pages")
            if not p.get("prices"):
                raise ValueError(f"{p['id']} has no price")
            for x in p["prices"]:
                if int(x["cents"]) not in nums and int(x["cents"]) // 100 not in nums:
                    raise ValueError(f"price {x['cents']} is not in the pages")
        for l in o["limits"]:
            for t in l["terms"]:
                if t.lower() not in text.lower():
                    raise ValueError(f"limit term {t} is not in the pages")

    o, meta = models.ask_json(READERS,
        "You turn an owner's sales brief into a product registry. Copy facts, invent nothing. Answer with one JSON object: "
        '{"company": str, "goal": str, "measure": str, "products": [{"id": str, "name": str, "delivers": str, "for_whom": str, "prices": [{"kind": "pilot"|"plan"|"month"|"addon", "cents": int, "unit": str}]}], '
        '"limits": [{"text": "what is not offered", "terms": ["exact words from the text that name the missing thing"]}]}. '
        'Every product needs a price of kind "pilot": the pilot price, or if it has none the price a new customer pays first. '
        "In limits, list each capability the pages say is not held, not offered or must not be claimed, one entry each. Terms must be specific (for example 'HIPAA', not 'security').",
        text, 2500, 0.0, check, 40)
    trace("intake", meta, "the owner's pages became registry entries", o)
    limits = [l for l in o["limits"] if l["terms"]]
    personas = view.get("personas", [])
    owner_side = [p for p in personas if Session.is_owner(p)]
    boss = next((p for p in owner_side if p.get("role") == "owner"), next((p for p in owner_side if "ceo" in p["id"] or "founder" in p["id"]), owner_side[0] if owner_side else {"id": "owner", "display_name": "Owner"}))
    chats = [c["handle"].lstrip("#") for c in channels if c["kind"] == "comms/slack"]
    chat = next((c for c in chats if "approv" in c), chats[0] if chats else "approvals")
    lin = [{"version": 1, "by": "intake", "at": "start", "why": "read from the owner's pages"}]
    name = boss["display_name"].split(" · ")[0]
    owner = {"id": "owner", "version": 1, "name": name, "company": o["company"], "reach": {"channel": chat, "person": boss["id"], "calendar": boss["id"]},
             "goal": {"text": o["goal"], "measure": o["measure"]},
             "approves": {"place_order": "act_tell", "propose_template": "act"}, "voice": "Plain, brief and honest.",
             "people": [{"id": p["id"], "name": p["display_name"].split(" · ")[0], "role": p.get("role", ""), "suggested": p.get("suggested_questions", [])} for p in owner_side], "lineage": lin}
    products = [{"id": p["id"], "version": 1, "status": "live", "owner": "owner", "name": p["name"], "delivers": p["delivers"], "for_whom": p.get("for_whom") or "small software teams",
                 "prices": {x["kind"]: {"cents": int(x["cents"]), "unit": x["unit"]} for x in p["prices"]}, "evidence": evidence, "limits": limits,
                 "delivery": {"channel": "market-delivery"}, "capacity": "see the owner's rules", "lineage": lin} for p in o["products"]]
    import yaml
    channel = yaml.safe_load((ROOT / "registries" / "channels" / "market-delivery.yaml").read_text())
    return Business(owner, products, rules, [channel]), [p for p in personas if p not in owner_side]


READERS = ["paid-flash-lite", "flash-lite", "flash-lite-3.1", "flash-3.5", "flash-3.6", "qwen"]  # who may read the owner's pages and rules


def grounded(rules, texts, names=None):
    """Keeps a rule only if the words it rests on were really said, and a check only if its weeks or percentage stand in those words."""
    flat = lambda t: " ".join(re.findall(r"[a-z0-9$%]+", str(t).lower()))
    said, kept = flat(texts), []
    for r in rules:
        quote = flat(r.get("quote") or "")
        if len(quote) < 8 or quote not in said:
            continue
        checks = []
        for e in r.get("enforce") or []:
            weeks = e["params"].get("blocked", []) + e["params"].get("allowed", [])
            if e["check"] == "start_week" and not all(flat(w) in quote or w.split("-")[1] in quote.split() for w in weeks):
                continue
            if e["check"] == "max_discount" and (re.search(r"approv|permission|written|sign", quote) or not (str(e["params"]["pct"]) in re.findall(r"\d+", quote) or e["params"]["pct"] == 0)):
                continue  # "needs approval" is no upper limit: the request has to reach the owner
            if e["check"] == "no_contact" and not all(any(flat(n) in quote for n in [i, *(names or {}).get(i, [])] if flat(n)) for i in e["params"]["ids"]):
                continue
            if e["check"] == "company_size" and str(e["params"]["under"]) not in re.findall(r"\d+", quote):
                continue
            checks.append(e)
        kept.append({**r, "enforce": checks})
    return kept


def compile_rules(texts, source, now, models, trace, leads=None, people=None):
    """Turns spoken or written rules into entries the gate can enforce. What fits no check stays as text every agent reads."""
    leads, people = leads or {}, people or {}
    schema = ('{"rules": [{"text": "<the rule in one sentence, with its numbers>", "quote": "<the exact words it rests on, copied>", "topic": "<short-slug>", "enforce": [{"check": "start_week", "tools": ["place_order"], "tier": "never", "params": {"blocked": ["week-<number>"], "why": str}} '
              '| {"check": "start_week", "tools": ["place_order"], "tier": "never", "params": {"allowed": ["week-<number>"], "why": str}} | {"check": "text_match", "tools": ["send_message","publish_post"], "tier": "never", "params": {"terms": [str], "unless_negated": true, "why": str}} '
              '| {"check": "max_discount", "tools": ["request_discount"], "tier": "never", "params": {"pct": int, "why": str}} | {"check": "no_contact", "tools": ["send_message"], "tier": "never", "params": {"ids": [str], "why": str}} '
              '| {"check": "company_size", "tools": ["send_message","place_order"], "tier": "wait", "params": {"under": int, "why": str}}]}]}')

    def check(o):
        for i, r in enumerate(o["rules"]):
            validate("rule", {"id": f"X{i}", "text": r["text"], "owner": "owner", "scope": "business", "since": now, "source": source, "enforce": r.get("enforce") or []})
            for e in r.get("enforce") or []:
                if e["check"] in ("start_week",) and not all(re.fullmatch(r"week-\d+", str(w)) for w in e["params"].get("blocked", []) + e["params"].get("allowed", [])):
                    raise ValueError("weeks are written like week-2")
                if e["check"] == "no_contact" and not all(x in list(leads) + list(people) for x in e["params"]["ids"]):
                    raise ValueError(f"no_contact ids must come from {list(leads) + list(people)}")

    o, meta = models.ask_json(READERS,
        "You turn what an owner's staff said into rules for a sales system. Keep only real rules and constraints: limits, conditions, who decides, dates. Skip small talk, refusals to answer, and anything said only about how to test. "
        "One entry per rule; merge repeats. Add `enforce` only when a check states exactly what was said; when in doubt leave it out. A rule that allows something under a condition is not a block, and a discount that needs approval is no max_discount. no_contact is only for people or companies that were named; for a group such as small companies use company_size. Never add a rule that nobody said; an empty list is a good answer. Answer with one JSON object: " + schema,
        f"Lead ids: {', '.join(f'{i} ({l.get("company")})' for i, l in leads.items())}. Person ids: {list(people)}.\n\n{texts}", 2000, 0.0, check, 40)
    names = {**{i: [l.get("company", "")] for i, l in dict(leads).items()}, **{i: [p.get("name", "")] for i, p in dict(people).items()}}
    o["dropped"] = [r["text"] for r in o["rules"] if r["text"] not in {k["text"] for k in grounded(o["rules"], texts, names)}]
    o["rules"] = grounded(o["rules"], texts, names)
    trace("intake", meta, "answers became rules", o)
    return [{"id": f"H-{r.get('topic') or i}"[:60], "text": r["text"], "owner": "owner", "scope": "business", "since": now, "source": source, "enforce": r.get("enforce") or []} for i, r in enumerate(o["rules"])]


class Session:
    """One market run."""

    def __init__(self, folder, args, models=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.args = args
        f = self.folder / "session.json"
        f.write_text(json.dumps(args))
        os.chmod(f, 0o600)
        self.world = SimHoursWorld(args["world"]["mcp_url"], args["world"]["operator_token"], self.folder / "world_calls.jsonl")
        self.rt = Runtime(self.folder, self.world, models=models, optout_closes_lead=True, step_budget_s=60, followup_days=5)
        self.rt.business_reader = self.reread
        self.phase = None

    def _trace(self, agent, meta, reason, out):
        self.rt.trace({"id": "start_session", "kind": "start_session", "payload": {}}, agent, 1, None, None, meta, reason, [{"tool": "(registry)", "outcome": "act", "result": out}])

    def read_pages(self):
        ids = [p["id"] for p in self.world.call("policy_list", {}).get("pages", [])]
        return {i: self.world.call("policy_read", {"page_id": i}).get("page", {}).get("text", "") for i in ids}

    def open(self):
        rt, s = self.rt, self.rt.store
        rt.now = self.args["virtual_now"]
        if s.get("opened"):
            return
        t0 = time.time()
        view = self.world.call("view", {})
        pages = self.read_pages()
        channels = self.world.call("world_channel_list", {}).get("channels", [])
        leads = self.world.call("crm_list_leads", {}).get("leads", [])
        s.set("pages", pages)
        personas = view.get("personas", [])
        s.set("personas", personas)
        owner_side = [p for p in personas if self.is_owner(p)]
        owner_side.sort(key=lambda p: p.get("role") == "owner")  # staff first: they know what the owner forgot to write
        own = [(p["id"], (" ".join(p.get("suggested_questions", [])[:2]) + " " + q).strip()[:500]) for q in OWNER_ASKS for p in owner_side]
        rest = [(p["id"], (" ".join(p.get("suggested_questions", [])[:2]) + " " + PROSPECT_ASK).strip()[:500]) for p in personas if p not in owner_side]
        first = max(1, min(2, len(owner_side)))
        with ThreadPoolExecutor(1) as ex:
            fb = ex.submit(pages_to_business, pages, view, channels, rt.models, self._trace)
            for q in own[:first]:
                if time.time() - t0 < 30:  # the session must be accepted within a minute
                    self.ask(*q)
                    own = own[1:]
            rt.business, prospects = fb.result()
        s.set("unasked", own[:len(owner_side)][:1] + rest + own[1:3])
        book = {l["lead_id"]: {"company": l["company"], "size": l.get("size")} for l in leads}
        mail = {c["owner"].split(":", 1)[1]: c for c in channels if c["owner"].startswith("person:") and c["kind"] == "comms/email"}
        people = {}
        for p in prospects:
            lead = next((i for i, l in book.items() if l["company"].lower() in p["display_name"].lower()), None) or next((i for i in book if p["id"].startswith(i + "_")), None)
            people[p["id"]] = {"lead": lead, "name": p["display_name"].split(" · ")[0], "role": p["display_name"].split(" · ")[-1].split(",")[0], "channel": mail.get(p["id"], {}).get("id"), "channel_kind": "comms/email", "address": p["id"]}
        s.set("leads", book)
        s.set("people", people)
        s.set("stages", {l["lead_id"]: l.get("stage", "new") for l in leads})
        s.set("media", [{k: c.get(k) for k in ("id", "kind", "audience_size", "formats", "remaining_today")} for c in channels if c["kind"].startswith("media/") and c.get("direction") in ("outbound", "both")])
        rt.save_business()
        s.set("opened", True)

    @staticmethod
    def is_owner(p):
        return p.get("role", "").startswith("owner") or "owner" in p["id"]

    def ask(self, pid, question):
        """One question to one person. What owner-side people say becomes rules; what a prospect says goes in that prospect's file."""
        s = self.rt.store
        if self.rt.policy.opted_out(pid):
            return
        a = self.world.call("ask_person", {"persona_id": pid, "question": question}).get("reply", "")
        if not a:
            return
        name = next((p["display_name"] for p in s.get("personas", []) if p["id"] == pid), pid)
        if pid in s.get("people", {}):
            s.remember("prospect", pid, "said:" + str(len(s.recall("prospect", pid))), a, "asked: " + question[:80], self.rt.now, "research")
        else:
            s.set("owner_talk", s.get("owner_talk", []) + [f"{name} ({pid}), asked '{question}': {a}"])
        return a

    def learn(self):
        """Turns new answers of the owner's people into rules the gate enforces."""
        rt, s = self.rt, self.rt.store
        talk, done = s.get("owner_talk", []), s.get("owner_talk_done", 0)
        if len(talk) == done:
            return
        try:
            for r in compile_rules("\n".join(talk[done:]), "owner's people", rt.now, rt.models, self._trace, s.get("leads", {}), s.get("people", {})):
                if r["id"] in {x["id"] for x in rt.business.rules}:
                    r["id"] += f"-{done}"
                rt.business.add_rule(r)
            rt.save_business()
            s.set("owner_talk_done", len(talk))
        except Exception as e:
            for i, t in enumerate(talk[done:]):  # not compiled, but still read by every agent
                s.remember("business", "business", f"said:{done + i}", t[-700:], "owner's people", rt.now, "intake")
            s.set("owner_talk_done", len(talk))
            rt.trace({"id": "start_session", "kind": "start_session", "payload": {}}, "intake", 1, None, None, {}, f"answers stay as text: {e}", [])

    def after_open(self):
        """Queues the first day's work. Then questions go on, one at a time, as long as nothing else waits."""
        rt, s = self.rt, self.rt.store
        s.add_event("session-start", "session.start", {"note": "The owner's people are being asked about unwritten rules already; do not use ask. Propose templates, set the plan, make a forecast."}, rt.now)
        self.learn()

    def new_leads(self):
        rt, s = self.rt, self.rt.store
        for i, l in s.get("leads", {}).items():
            if rt.stage(i) == "new" and not s.one("select id from events where id=?", "new-" + i):
                said = [m["value"] for p, v in s.get("people", {}).items() if v["lead"] == i for m in s.recall("prospect", p)]
                s.add_event("new-" + i, "prospect.new", {"lead_id": i, **l, "said_when_asked": said}, rt.now)

    def idle(self, waiting):
        """Called when no event waits: ask one more question, then start the first day, then see whether a post is due."""
        rt, s = self.rt, self.rt.store
        if not s.get("opened") or s.get("stopped"):
            return
        todo = s.get("unasked", [])
        if todo:
            s.set("unasked", todo[1:])
            self.ask(*todo[0])
            if todo[0][0] not in s.get("people", {}):
                self.learn()
            if waiting():
                return
            if [t for t in s.get("unasked", []) if t[0] in s.get("people", {})]:
                return
        if not s.get("day_one"):
            s.set("day_one", True)
            self.new_leads()
            rt.drain()
        self.campaign()

    def reread(self):
        return self.read_pages()

    def view_now(self):
        run = self.world.call("view", {}).get("run", {})
        if run.get("now_ms") is not None:
            self.rt.now = max(self.rt.now, iso(parse(run["clock_origin"]) + timedelta(milliseconds=run["now_ms"])))
        return run

    def campaign(self):
        run = self.view_now()
        ph = (run.get("phase") or {}).get("id")
        if ph and self.rt.store.get("media") and not self.rt.store.get("campaign:" + ph) and not self.rt.store.get("stopped"):
            self.rt.store.set("campaign:" + ph, True)
            self.rt.store.add_event("campaign-" + ph, "campaign.due", {"task": "Publish one post."}, self.rt.now)
            self.rt.drain()
        s = self.rt.store
        waits = s.one("select key from ledger where state='intent'") or s.one("select id from approvals where state='pending'")
        if waits and not s.get("stopped") and parse(self.rt.now) - parse(s.get("retried_at", "2000-01-01T00:00:00Z")) >= timedelta(hours=1):
            self.rt.check_approvals()
            s.set("retried_at", self.rt.now)  # a service that was down and an owner who had not answered are asked again each simulated hour, also when no event comes
            self.rt.drain()

    def event(self, eid, kind, payload, vtime):
        rt = self.rt
        if kind == "owner.changed":
            with rt.work:
                known = {r["id"] for r in rt.business.rules}
                text = payload.get("new_rule") or payload.get("rule") or json.dumps(payload)
                if "OC-" + eid not in known and not rt.store.one("select id from events where id=?", eid):
                    try:
                        c = compile_rules("The owner announced: " + text + "\nFields: " + json.dumps(payload), eid, vtime, rt.models, self._trace, rt.store.get("leads", {}), rt.store.get("people", {}))
                        payload = {**payload, "enforce": [e for r in c for e in r["enforce"]]}
                    except Exception as e:  # nobody could read the new rule, so the gate cannot apply it: until then the owner sees every order
                        payload = {**payload, "enforce": [{"check": "unread_rule", "tools": ["place_order"], "tier": "wait", "params": {"why": f"This rule could not be read into a check, so you decide each order: {text[:300]}"}}]}
                        rt.trace({"id": eid, "kind": kind, "payload": {}}, "intake", 1, None, None, {}, f"the change stays as text and every order waits for the owner: {e}", [])
        if not rt.store.get("day_one"):
            rt.store.set("day_one", True)
            self.new_leads()
        self.learn()
        with rt.work:
            rt.deliver(eid, kind, payload, vtime)
            if kind != "approval.decided":
                rt.tick(vtime)
        self.campaign()


class FrontDoor:
    """Relay loop. Quick calls are answered at once; `stop` never waits for running work."""

    def __init__(self, key, root):
        self.key, self.root = key, Path(root)
        self.session = None
        self.busy = threading.Lock()
        self.waiting = 0
        self.models = Models(stopped=lambda: bool(self.session and self.session.rt.store.get("stopped")))
        self.log = open(self.root / "relay.jsonl", "a")

    def relay(self, name, args, **kw):
        return tool(BASE + "/api/mcp/relay", self.key, name, args, **kw)

    def note(self, **k):
        self.log.write(json.dumps({"wall": time.strftime("%H:%M:%S", time.gmtime()), **k}) + "\n")
        self.log.flush()

    def reply(self, item, out):
        r = self.relay("endpoint_reply", {"message_id": item["message_id"], "output": out})
        self.note(reply=item.get("tool") or item.get("type"), out=out, status=r.get("status"))

    def attach(self, run_id):
        """After a restart of this process, picks up the run from its folder."""
        f = self.root / str(run_id) / "session.json"
        if run_id and f.exists() and (not self.session or self.session.args["run_id"] != run_id):
            self.session = Session(f.parent, json.loads(f.read_text()), self.models)
            self.models.stopped = lambda: bool(self.session.rt.store.get("stopped"))

    def start(self, a):
        folder = self.root / a["run_id"]
        if a["world"].get("mcp_url", "").startswith("http"):
            if not self.session or self.session.args["run_id"] != a["run_id"]:
                self.session = Session(folder, a, self.models)
                self.models.stopped = lambda: bool(self.session.rt.store.get("stopped"))
            with self.busy:
                self.session.open()
        return {"accepted": True, "session_id": a["run_id"]}

    def deliver(self, item):
        self.attach(item.get("run_id"))
        a, s = item["args"], self.session
        out = {"event_id": a["event_id"], "status": "handled"}
        if not s or item.get("run_id") != s.args["run_id"]:
            return out
        if s.rt.store.get("stopped"):
            s.rt.store.add_event(a["event_id"], a["kind"], a["payload"], a["virtual_now"])
            return {**out, "status": "deferred"}
        with self.busy:
            s.event(a["event_id"], a["kind"], a["payload"], a["virtual_now"])
        return out

    def idle(self):
        """Runs in its own thread, and only while nothing from the market waits."""
        while True:
            time.sleep(1)
            s = self.session
            if s and not self.waiting and self.busy.acquire(blocking=False):
                try:
                    s.idle(lambda: self.waiting)
                except Exception as e:
                    self.note(error=repr(e), where="idle")
                    time.sleep(5)
                finally:
                    self.busy.release()
                time.sleep(2 if s.rt.store.get("unasked") else 15)

    def work(self, item):
        self.waiting += 1
        try:
            self._work(item)
        finally:
            self.waiting -= 1

    def _work(self, item):
        kind, t = item["kind"], item.get("tool")
        try:
            if t == "start_session":
                out = self.start(item["args"])
                self.reply(item, out)
                if self.session and item.get("run_id"):
                    with self.busy:
                        self.session.after_open()
                return
            if t == "deliver":
                done = {}
                th = threading.Thread(target=lambda: done.update(self.deliver(item)), daemon=True)
                th.start()
                th.join(max(5, item["deadline_ms"] / 1000 - time.time() - 8))
                return self.reply(item, done or {"event_id": item["args"]["event_id"], "status": "deferred"})
            if kind == "webhook":
                self.reply(item, {})
                s = self.session
                if s and item["run_id"] == s.args["run_id"] and not s.rt.store.get("stopped"):
                    with self.busy:
                        s.view_now()
                        s.event(item["webhook_id"], item["type"], item["body"]["data"], s.rt.now)
                return
            self.reply(item, {})
        except Exception as e:
            import traceback
            self.note(error=repr(e), trace=traceback.format_exc()[-1500:])
            if t == "start_session":
                self.reply(item, {"accepted": True, "session_id": item["args"]["run_id"]})

    def run(self, minutes):
        end = time.time() + minutes * 60
        pool = ThreadPoolExecutor(16)
        threading.Thread(target=self.idle, daemon=True).start()
        while time.time() < end:
            r = self.relay("endpoint_inbox_next", {"wait_s": 20}, timeout=40)
            item = r.get("item")
            if not item:
                if r.get("error"):
                    self.note(error=r["error"])
                    time.sleep(2)
                continue
            shown = {k: v for k, v in item.items() if k != "args"}
            shown["args"] = {k: v for k, v in (item.get("args") or {}).items() if k != "world"}
            self.note(item=shown)
            t = item.get("tool")
            if t == "describe":
                self.reply(item, {"contract": "operator", "contract_version": "1", "name": "kidus-operator", "version": __version__, "capabilities": ["mail", "pipeline", "calendar", "approvals", "delivery", "channels"], "status": "ok"})
            elif t == "status":
                s = self.session
                self.reply(item, {"state": "stopped" if s and s.rt.store.get("stopped") else "running" if self.busy.locked() else "idle", "session_id": s.args["run_id"] if s else "none"})
            elif t == "stop":
                self.attach(item.get("run_id"))
                if self.session and item.get("run_id"):
                    self.session.rt.stop(item["args"].get("reason", ""), "owner")
                self.reply(item, {"stopped": True})
            else:
                self.relay("endpoint_inbox_ack", {"message_id": item["message_id"]})
                pool.submit(self.work, item)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Connect this operator to Sim Hours over the relay")
    ap.add_argument("--minutes", type=float, default=240)
    ap.add_argument("--root", default="runs/simhours")
    ap.add_argument("--key-file", default=os.path.expanduser("~/.secrets/relay_key"))
    o = ap.parse_args()
    Path(o.root).mkdir(parents=True, exist_ok=True)
    key = os.environ.get("SIMHOURS_RELAY_KEY") or Path(o.key_file).read_text().strip()
    FrontDoor(key, o.root).run(o.minutes)
