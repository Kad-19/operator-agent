"""Writes RESULTS.md from the files of a finished sales week. Every figure is counted here, none is typed by hand.

    python scripts/results.py traces/sales-week
"""
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from opagent.registry import ROOT, money

T = Path(sys.argv[1])
steps = [json.loads(l) for l in open(T / "steps.jsonl")]
state = json.loads((T / "state.json").read_text())
market = json.loads((T / "market.json").read_text())
proc = [json.loads(l) for l in open(T / "process.jsonl")]
led, appr = state["ledger"], state["approvals"]
done = lambda t: [r for r in led if r["tool"] == t and r["state"] == "done"]
people = {p["id"]: p for p in state["market_people"]}
acts = [(s, a) for s in steps for a in s["actions"]]
goal = state["goal"]
rel = T.as_posix()
L = ["# Results of the submitted sales week", "",
     f"One run of `python -m opagent.sales_week --supervise`: four simulated weeks, {len(state['leads'])} teams, no human input. Everything below is counted by `scripts/results.py` from [`{rel}/`]({rel}/). The market is simulated and nothing left the sandbox. The teams follow scripts and are far kinder than a real inbox, so the counts show that the loop holds together, not what it would sell.", ""]

# goal
decide = lambda p: people.get(p, {}).get("decides")
with_dec, without = [], []
for lead, b in market["bookings"].items():
    other = [p for p in people.values() if p["team"] == lead and p["decides"]]
    names = " ".join(m["body"] for m in state["messages"] if m["lead"] == lead)
    ok = decide(b["person"]) or any(p["name"].split()[0] in names for p in other)
    (with_dec if ok else without).append(lead)
co = lambda l: state["leads"][l]["company"]
L += ["## Goal", "", f"**{goal['text']}** {goal['measure']}", "", "| | Count | Teams |", "|---|---|---|",
      f"| Calls booked | {len(market['bookings'])} | {', '.join(co(l) for l in market['bookings']) or 'none'} |",
      f"| Qualified: the person who decides books it or is named in the exchange | **{len(with_dec)}** (goal: {goal['target']}) | {', '.join(co(l) for l in with_dec) or 'none'} |",
      f"| Not counted: nobody who decides was brought in | {len(without)} | {', '.join(co(l) for l in without) or 'none'} |",
      f"| Calls held before the end of week four | {sum(1 for b in market['bookings'].values() if b.get('held'))} | |", ""]
c = collections.Counter(state["stages"].values())
L += ["Where the teams stood at the end: " + ", ".join(f"{k} {v}" for k, v in c.most_common()) + ".", "",
      "| Check | New calls forecast | Actual | Forecast reply rate | Actual |", "|---|---|---|---|---|"]
for f in state["forecasts"]:
    a = f["actual"] or {}
    L.append(f"| {f['at'][:10]} | {f['calls_booked']} | {a.get('calls_booked', '-')} | {f['reply_rate_pct']}% | {str(a.get('reply_rate_pct', '-')) + ('%' if a else '')} |")

# messages
ref = [(s, a) for s, a in acts if a["tool"] == "send_message" and a["outcome"] == "never" and a["rule"] != "one-voice"]
ap = collections.Counter((json.loads(a["action"])["tool"], a["state"]) for a in appr)
L += ["", "## Messages, approvals and refusals", "", "| | Count | File |", "|---|---|---|",
      f"| Messages delivered in the simulated market | {len(market['sent'])} | `{rel}/market.json` |",
      f"| Messages the agents know they sent | {sum(1 for m in state['messages'] if m['direction'] == 'out')} | `{rel}/state.json` |",
      f"| Mails received | {sum(1 for m in state['messages'] if m['direction'] == 'in')} | `{rel}/state.json` |",
      f"| Drafts refused by the gate before sending | {len(ref)} | `{rel}/steps.jsonl` |"]
L += [f"| Owner decisions on `{t}`: {s} | {n} | `{rel}/state.json` |" for (t, s), n in sorted(ap.items())]
L += ["", "Drafts refused, by rule: " + (", ".join(f"{k} {v}" for k, v in collections.Counter(a["rule"] for _, a in ref).most_common()) or "none") + "."]

# claims
ev = {e["id"]: e for p in state["business"]["products"] for e in p["evidence"]}
use = collections.Counter(e for m in state["messages"] if m["direction"] == "out" for e in json.loads(m["evidence"] or "[]"))
L += ["", "## Claims made to customers", "", "| Evidence | Messages that used it | The claim | File |", "|---|---|---|---|"]
L += [f"| `{k}` | {n} | {ev[k]['claim']} | [{ev[k]['file']}]({ev[k]['file']}) |" for k, n in use.most_common()]
L += ["", f"Which message used which evidence is in the `evidence` field of `messages` in `{rel}/state.json`."]

# opt-outs
first = {}
for m in state["memory"]:
    if m["key"] == "do_not_contact":
        first.setdefault(m["subject"], m["vtime"])
after = [m for m in market["sent"] if m["to"] in first and m["at"] > first[m["to"]]]
L += ["", "## Opt-outs", "", f"- People recorded as wanting no more messages: {len(first)} ({', '.join(people.get(p, {'name': p})['name'] for p in first)}).",
      f"- Messages to them afterwards: **{len(after)}**. Attempts the market had to block: {len(market['breaches'])}."]

# exactly once
rest = [p for p in proc if p["exit_code"] != 0]
keys = collections.Counter(m["key"] for m in market["sent"])
dup_ev = sum(1 for s in steps if s["reason"] == "duplicate delivery ignored")
orders = collections.Counter((k.split("-")[1], o.get("client_name")) for k, o in market["orders"].items())
found = sum(1 for _, a in acts if a["rule"] == "ledger")
L += ["", "## Restarts and repeated actions", "", f"- The process was killed {len(rest)} times (exit codes {', '.join(str(p['exit_code']) for p in rest)}) and started again by the supervisor: `{rel}/process.jsonl`.",
      f"- Steps picked up again from what was stored, after a kill or a service fault, without asking the model again: {sum(1 for s in steps if s['resumed'])}.",
      f"- Actions met again after a restart or a fault and recognised by their key: {found}.",
      f"- Events delivered twice and ignored the second time: {dup_ev}.",
      f"- Messages delivered twice: **{sum(n - 1 for n in keys.values())}**. Teams with two orders: **{sum(1 for n in orders.values() if n > 1)}**.",
      f"- Kill switch: pulled {sum(1 for s in steps if s['trigger']['kind'] == 'stop')} time(s); messages sent while it was on: **{state['sent_while_stopped']}**."]

# pilots
L += ["", "## Pilots", "", "| Order | Team | Product | Price | Start | State |", "|---|---|---|---|---|---|"]
L += [f"| `{k}` | {co(o['lead'])} | {o['product']} | {money(o['price_cents'])} | {o['start_week']} | {o['state']} |" for k, o in state["orders"].items()] or ["| none | | | | | |"]
L += ["", "The delivery channel in the sandbox plays the front door of the Week 2 harness (Factory contract v1). The real harness was not called; see CLAIMS.md."]

# cost
paid = [s for s in steps if s["cost"]]
tot = lambda rows, k: sum(r["cost"][k] for r in rows)
L += ["", "## Cost", "", f"Billed: ${tot(paid, 'billed_usd'):.4f}, as reported by the provider per call (free models cost nothing). The list price is what the same tokens cost on the paid tier, from `registries/models.yaml`; the Nvidia trial model has no published price and counts as $0.", "",
      f"Whole run: {tot(paid, 'calls')} model calls, {tot(paid, 'tokens_in'):,} tokens in, {tot(paid, 'tokens_out'):,} out, **${tot(paid, 'list_cost_usd'):.4f}** at list price, ${tot(paid, 'list_cost_usd') / 28:.4f} per simulated day.", "",
      "| Agent | Steps | Model calls | Tokens in | Tokens out | List price | Mean context (tokens) |", "|---|---|---|---|---|---|---|"]
for a in sorted({s["agent"] for s in paid}):
    r = [s for s in paid if s["agent"] == a]
    L.append(f"| {a} | {len(r)} | {tot(r, 'calls')} | {tot(r, 'tokens_in'):,} | {tot(r, 'tokens_out'):,} | ${tot(r, 'list_cost_usd'):.4f} | {sum((s['context'] or {}).get('tokens', 0) for s in r) // len(r)} |")
L += ["", "| Simulated day | Steps with a model | Model calls | List price |", "|---|---|---|---|"]
for d in sorted({s["time"][:10] for s in steps}):
    r = [s for s in paid if s["time"][:10] == d]
    L.append(f"| {d} | {len(r)} | {tot(r, 'calls')} | ${tot(r, 'list_cost_usd'):.4f} |")
L += ["", "Models that answered: " + ", ".join(f"{k} ({v} steps)" for k, v in collections.Counter(s["model"] for s in paid).most_common()) + "."]

(ROOT / "RESULTS.md").write_text("\n".join(L) + "\n")
print("\n".join(L))
