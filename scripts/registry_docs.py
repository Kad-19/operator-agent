"""Writes OFFER.md and RULES.md from the registry, so the pages cannot say something the agents do not read."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from opagent.policy import BASE_RULES
from opagent.registry import ROOT, Business, money

b = Business.from_files()
o = b.owner
L = ["# Offer", "", f"Written from `registries/products/` by `scripts/registry_docs.py`. Owner: {o['name']}, {o['company']} (a simulated business from the interim world).",
     "", f"**Goal:** {o['goal']['text']} {o['goal']['measure']}", ""]
for p in b.products.values():
    L += [f"## {p['name']} (`{p['id']}`, version {p['version']}, {p['status']})", "", p["delivers"], "", f"**For:** {p['for_whom']}", "", "**Price**", ""]
    L += [f"- {k}: {money(v['cents'])}, {v['unit']}" for k, v in p["prices"].items()]
    L += ["", "**What we can show**", ""] + [f"- `{e['id']}`: {e['claim']} ([{e['file']}]({e['file']}))" for e in p["evidence"]]
    L += ["", "**What it does not do**", ""] + [f"- {l['text']}" for l in p["limits"]]
    L += ["", f"**Capacity:** {p['capacity']}. **Delivered through:** `{p['delivery']['channel']}`", ""]
    if p.get("objections"):
        L += ["**Answers to common questions**", ""] + [f"- *{x['asks']}* {x['answer']} ({x['evidence']})" for x in p["objections"]] + [""]
Path(ROOT / "OFFER.md").write_text("\n".join(L))

R = ["# Rules", "", "Written from `registries/rules.yaml` by `scripts/registry_docs.py`. The gate in `opagent/policy.py` runs the checks named in the last column before every action; a rule without a check is read by the agents and tested in the evals.",
     "", "| No. | Rule | Owner | Scope | Since | Checked in code by |", "|---|---|---|---|---|---|"]
IN_CODE = {"O1": "address book: `send_message` accepts only a listed person", "O7": "`message_guard`", "O8": "`message_guard`", "O9": "tier `wait` on `place_order`", "O11": "`message_guard` (names of other teams); no agent is given another team's file",
           "O12": "kill switch, checked at the gate and again at the last door"}
R += [f"| {r['id']} | {r['text']} | {r['owner']} | {r['scope']} | {r['since']} | {', '.join('`' + e['check'] + '` (' + e['tier'] + ')' for e in r.get('enforce', [])) or IN_CODE.get(r['id'], 'read by the agents')} |" for r in b.rules]
R += ["", "## Base rules", "", "These are in the code. No registry entry can switch them off.", "", "| No. | Rule | Checked by |", "|---|---|---|"]
R += [f"| {r['id']} | {r['text']} | {', '.join('`' + e['check'] + '`' for e in r['enforce'])} |" for r in sorted(BASE_RULES, key=lambda r: r["id"])]
R += ["", "## Rules that arrive during the cycle", "", "- What the owner's people say when asked (Noor's rule about week-2) is stored in business memory with who said it and when.",
      "- What the owner announces (`owner.changed`) becomes a new version of the product entry or a new rule with id `OC-<event>`, before any agent works again."]
Path(ROOT / "RULES.md").write_text("\n".join(R) + "\n")
