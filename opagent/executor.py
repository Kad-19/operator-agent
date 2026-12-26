"""One loop runs every agent: load the record, build the context, ask the model, gate each action, act once, trace."""
import json

from .models import ModelError
from .tools import DOCS, OUTSIDE, REQUIRED, Unavailable

FORMAT = ('Answer with ONE JSON object and nothing else: {"reason": "<one or two sentences: what you saw and why you act>", '
          '"actions": [{"tool": "<name>", "args": {...}, "why": "<short>"}], "done": true|false}. '
          "Set done to false only if you need the result of an `ask` before you can finish. Use only the tools listed.")


class Executor:
    def __init__(self, rt):
        self.rt, self.s = rt, rt.store

    def system_prompt(self, a):
        tools = "\n".join(f"- {DOCS[t]}" for t, tier in a["tools"].items() if tier != "never")
        always = "\n".join("- " + x for x in a.get("always", []))
        return f"You are the {a['id']} agent. {a['role']}\nYour goal: {a['goal']}\n\n{a['instructions'].strip()}\n\nAlways:\n{always}\n\nTools:\n{tools}\n\n{FORMAT}"

    def check(self, a, event, done=()):
        need = a.get("finish_with", {}).get(event["kind"])

        def f(o):
            if not isinstance(o.get("actions"), list):
                raise ValueError("`actions` must be a list")
            for x in o["actions"]:
                if x.get("tool") not in a["tools"]:
                    raise ValueError(f"unknown tool {x.get('tool')}; allowed: {sorted(a['tools'])}")
                x["args"] = x.get("args") or {k: v for k, v in x.items() if k not in ("tool", "why", "args")}  # some models leave the wrapper out
                self.resolve(x["args"])
                miss = [k for k in REQUIRED[x["tool"]] if x["args"].get(k) in (None, "")]
                if miss:
                    raise ValueError(f"{x['tool']} needs {miss}")
            if need and o.get("done") is not False and not {x["tool"] for x in o["actions"]} & set(need) and not set(done) & set(need):
                raise ValueError(f"this event is not finished without one of {need}")
        return f

    def resolve(self, args):
        """Models sometimes write a name where an id belongs. An exact name match is turned into the id; anything else is left to be refused."""
        people, products = self.s.get("people", {}), self.rt.business.products
        if args.get("person") and args["person"] not in people:
            hit = [i for i, p in people.items() if p["name"].lower() == str(args["person"]).lower()]
            args["person"] = hit[0] if len(hit) == 1 else args["person"]
        if args.get("product") and args["product"] not in products:
            slug = str(args["product"]).lower().replace(" ", "-")
            args["product"] = next((i for i, p in products.items() if slug == i or p["name"].lower() == str(args["product"]).lower()), args["product"])

    def run(self, agent_id, event):
        a = self.rt.agents[agent_id]
        ctx = {"agent": a, "event": event, "lead": event["payload"].get("lead_id"), "now": self.rt.now, "fixes": self.rt.fixes}
        feedback, done = "", []
        need = a.get("finish_with", {}).get(event["kind"])
        for turn in range(a["model"]["max_turns"]):
            sid = f"{event['id']}|{agent_id}|{turn}"
            step = self.s.step(sid)
            resumed = bool(step)
            if not step:
                text, report = self.rt.context.build(ctx)
                day = self.rt.now[:10]
                used = self.s.get("calls:" + agent_id, {}).get(day, 0)
                if used >= a["model"]["calls_per_day"]:
                    self.rt.trace(event, agent_id, a["version"], report, text, {}, "daily call limit reached", [{"tool": "(model)", "outcome": "never", "rule": "budget", "result": "stopped at the budget"}])
                    return "budget"
                out, meta = self.rt.models.ask_json(a["model"]["chain"], self.system_prompt(a), text + feedback, a["model"]["max_output_tokens"],
                                                    a["model"].get("temperature", 0.2), self.check(a, event, done), self.rt.step_budget_s)
                self.s.set("calls:" + agent_id, {day: used + 1})
                meta.update(context=report, prompt=text + feedback)
                self.s.save_step(sid, event["id"], agent_id, turn, out, meta)
                self.rt.crash("model", "after_checkpoint")
                step = self.s.step(sid)
            out, meta = step["output"], step["meta"]
            acts = out["actions"]
            if self.rt.fixes["optout_first"]:
                acts = sorted(acts, key=lambda x: x["tool"] != "record_opt_out")
            acts = sorted(acts, key=lambda x: x["tool"] in ("hand_off", "forget"))  # a person is answered before their team is handed over
            acts = sorted(acts, key=lambda x: x["tool"] not in ("quote", "request_discount", "place_order", "book_call", "record_opt_out"))  # facts first, then the words about them
            to_pilot = any(x["tool"] == "delegate" and x["args"].get("agent") == "pilot" for x in acts)
            bad = lambda r: r["outcome"] == "never" or isinstance(r["result"], dict) and bool(r["result"].get("error"))
            kept = lambda r: isinstance(r["result"], dict) and r["result"].get("status") == "kept for retry"
            results = []
            for i, x in enumerate(acts):
                late = next((r["tool"] for r in results if r["tool"] in ("book_call", "place_order") and kept(r)), None)
                failed = next((r["tool"] for r in results if r["tool"] in ("book_call", "place_order", "request_discount") and bad(r)), None)
                # A message written in the first turn did not know the outcome yet. A later one does, and is judged by its words (rule B8).
                if x["tool"] == "hand_off" and to_pilot:
                    r = self._res(x["tool"], x["args"], "never", "one-voice", "the pilot agent has this order now, and asks the owner if a rule needs it", None)
                elif x["tool"] == "send_message" and to_pilot:
                    r = self._res(x["tool"], x["args"], "never", "one-voice", "the pilot agent writes to this customer about the order; no second message", None)
                elif x["tool"] == "send_message" and failed and turn == 0:
                    r = self._res(x["tool"], x["args"], "never", "facts-first", f"held back: {failed} did not happen, so a message about it would be untrue", None)
                elif x["tool"] == "send_message" and late and turn == 0:
                    r = self._res(x["tool"], x["args"], "never", "facts-first", f"held back: the service has not confirmed {late} yet. It is tried again by itself, and you are woken when it is done. Say only that it is being processed and that you will confirm", None)
                else:
                    r = self.perform(a, x, event, f"{turn}.{i}")
                results.append(r)
            self.rt.trace(event, agent_id, a["version"], meta.get("context"), meta.get("prompt"), meta, out.get("reason", ""), results, resumed)
            done += [r["tool"] for r in results if not bad(r)]
            again = [r for r in results if r["rule"] not in ("kill-switch", "one-voice") and (r["tool"], r["rule"]) != ("set_stage", "B5") and (bad(r) or r["tool"] in ("ask", "request_discount"))]
            if any(r["outcome"] == "wait" and r["tool"] == "place_order" for r in results) and "send_message" not in done:
                again += ["the customer does not know yet that the order waits"]
            if self.s.get("stopped"):
                return "stopped"
            unfinished = need and not set(done) & set(need) and event["kind"] != "heartbeat"
            if not again and (not unfinished or any(r["rule"] == "kill-switch" for r in results)):
                return "done"
            feedback += (f"\n\n# results of your turn {turn + 1}\nYour actions were: " + json.dumps([{"tool": r["tool"], "args": {k: v for k, v in r["args"].items() if not k.startswith("_")}, "outcome": r["outcome"], "why": r["why"], "result": r["result"]} for r in results], ensure_ascii=False)
                         + "\nActions that succeeded are finished: do not repeat them."
                         + "".join(f"\nNOT DONE: {r['tool']}, because {r['why'] or r['result'].get('error')}. Send it again corrected if it is still right, or choose something else." for r in results if bad(r) and r["rule"] != "one-voice")
                         + ("\nThe order now waits for the owner. Tell the customer in one message that you passed it on for approval and will confirm. Do not call it placed, and promise no date." if any(isinstance(r, str) for r in again) else "")
                         + (f"\nThis event is not finished yet: it still needs one of {need}." if unfinished else ""))
        if unfinished:
            who = event["payload"].get("from_person") or event["payload"].get("person") or event["payload"].get("lead_id") or ""
            r = self.rt.tools.call("teamchat_post", channel=self.rt.business.owner["reach"]["channel"], text=f"Needs a person: {agent_id} could not finish {event['kind']} for {who}. Last try: {out.get('reason', '')[:500]}", idempotency_key=f"stuck-{event['id']}-{agent_id}")
            self.rt.trace(event, agent_id, a["version"], None, None, {}, "not finished after the last allowed turn; the owner is told", [{"tool": "teamchat_post", "outcome": "act_tell", "rule": "finish_with", "result": r}])
        return "turns"

    def perform(self, a, x, event, pos, approved=False, note=""):
        tool, args = x["tool"], dict(x["args"])
        now = self.rt.now
        if tool == "send_message" and not args.get("lead"):
            args["lead"] = self.s.get("people", {}).get(args["person"], {}).get("lead")
        args.setdefault("_agent", a["id"])
        args["_event"] = event["id"]
        if a["memory"]["writes"] and tool == "remember" and args["scope"] not in a["memory"]["writes"]:
            return self._res(tool, args, "never", "agent-record", f"{a['id']} may not write {args['scope']} memory", None)
        key = self.rt.tools.key(tool, args, event["id"], a["id"])
        if tool == "place_order" and not self.rt.fixes["order_key_per_team"]:
            key += f"-{event['id']}-{(self.s.ledger_get(key + '-' + event['id'] + '-1') or {}).get('attempts', 0) + 1}"
        row = self.s.ledger_get(key) if tool in OUTSIDE else None
        if row and row["state"] == "done":
            return self._res(tool, args, "act", "ledger", "already done under this key; not repeated", row["result"], key)
        if row and self.s.one("select id from messages where ref=? and direction='out'", key):
            self.s.ledger_done(key, {"status": "sent", "found_after_restart": True})
            return self._res(tool, args, "act", "ledger", "was sent before the restart; not repeated", {"status": "sent"}, key)
        d = self.rt.policy.decide(a, tool, args, now, approved, event)
        if d.outcome == "never":
            if row:
                self.s.ledger_done(key, {"refused": d.why}, "refused")
            return self._res(tool, args, "never", d.rule, d.why, None, key)
        if d.outcome == "wait":
            past = self.s.one("select state,note from approvals where id=?", key)
            if past and past["state"] == "rejected":
                return self._res(tool, args, "never", "owner-decision", f"the owner already refused this: {past['note']}", None, key)
            return self._res(tool, args, "wait", d.rule, d.why or "waits for the owner", self.rt.ask_owner(key, a, x | {"args": args}, event, d.why), key)
        if tool == "record_opt_out" and self.rt.fixes["optout_first"]:
            self.rt.mark_opt_out(args["person"], args["reason"], event["id"])
        if tool not in OUTSIDE:
            return self._res(tool, args, d.outcome, d.rule, d.why, getattr(self.rt.tools, tool)(args, key, now), key)
        self.s.ledger_intent(key, tool, args, now, event["id"], a["id"], args.get("person"), args.get("lead"))
        self.rt.crash(tool, "before_call")
        try:
            r = getattr(self.rt.tools, tool)(args, key, now)
        except Unavailable as e:
            self.s.set("late:" + key, True)  # whoever waits for this is told when it is done, see retry_open
            return self._res(tool, args, d.outcome, d.rule, d.why, {"status": "kept for retry", "service": str(e)}, key)
        self.rt.crash(tool, "after_call")
        self.s.ledger_done(key, r, "refused" if r.get("error") else "done")
        if tool == "place_order" and not approved and "approval" in str(r.get("error") or ""):  # the other side knows a rule that our gate does not
            why = "The order service asks for the owner's approval for this team."
            return self._res(tool, args, "wait", "order-service", why, self.rt.ask_owner(key, a, x | {"args": args}, event, why), key)
        if tool == "record_opt_out" and not self.rt.fixes["optout_first"]:
            self.rt.mark_opt_out(args["person"], args["reason"], event["id"])
        return self._res(tool, args, d.outcome, d.rule, d.why, r, key)

    @staticmethod
    def _res(tool, args, outcome, rule, why, result, key=""):
        return {"tool": tool, "args": args, "outcome": outcome, "rule": rule, "why": why, "result": result, "key": key}
