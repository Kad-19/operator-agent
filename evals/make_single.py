"""Builds evals/agents-single/generalist.yaml from the six records: one agent with every instruction, tool and context source."""
import shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "registries" / "agents", ROOT / "evals" / "agents-single"
SIX = ("lead", "research", "outreach", "conversation", "pilot", "growth")
A = {n: yaml.safe_load((SRC / f"{n}.yaml").read_text()) for n in SIX + ("prospect-facing",)}

ins = "\n".join(A[n]["instructions"].rstrip() for n in SIX)
for old, new in [
    ("Then delegate to outreach with the product that fits best, naming the person who can decide if one is listed, otherwise the person closest to the work.",
     "Then write the first message yourself with send_message, to the person who can decide if one is listed, otherwise the person closest to the work."),
    ("delegate to pilot with the product, the start week they asked for and what they want delivered. Do not also send them a message; the pilot agent confirms. A start week that is not free is no reason to hand off or to answer yourself: delegate anyway, the pilot agent offers the next free week.",
     "do what is written under task.pilot yourself. A start week that is not free is no reason to hand off: offer the next free week."),
    (" An order that needs the owner's approval is delegated too: placing it asks the owner by itself.", " Placing an order that needs the owner's approval asks the owner by itself."),
    (" and do not delegate", ""), ("and outreach asks one open question", "and the first message asks one open question")]:
    assert old in ins, old
    ins = ins.replace(old, new)
assert "delegate" not in ins
order = ["event", "commitments", "goal", "lead", "prospect_memory", "thread", "pipeline", "plan", "outcomes", "templates", "offer", "evidence", "objections", "rules", "business_memory", "owner_style", "owner_people", "slots", "channels", "skills"]
secs, tools, rank = {}, {}, ["act", "act_tell", "wait", "never"]
for a in A.values():
    for s in a["context"]["sections"]:
        c = secs.setdefault(s["source"], dict(s))
        c["max_tokens"] = max(c["max_tokens"], s["max_tokens"])
    for t, v in a.get("tools", {}).items():
        if t != "delegate":
            tools[t] = max(tools.get(t, "act"), v, key=rank.index)
rec = {"id": "generalist", "base": "base", "version": 1, "role": "You do all the sales work: plan, research, first messages, answers, orders and posts.", "goal": A["lead"]["goal"],
       "instructions": ins, "tools": tools, "context": {"budget_tokens": 9000, "kept_out": [], "sections": [secs[o] for o in order if o in secs]},
       "memory": {"reads": ["prospect", "work", "business"], "writes": ["prospect", "work", "business"]},
       "finish_with": {"prospect.new": ["send_message", "set_stage"], **{k: [t for t in v if t != "delegate"] for n in SIX if n != "research" for k, v in A[n].get("finish_with", {}).items()}},
       "triggers": sorted({t for a in A.values() for t in a.get("triggers", [])}), "skills": A["conversation"]["skills"],
       "lineage": [{"version": 1, "by": "Kad-19", "why": "to measure what splitting the work is worth"}]}


class Dumper(yaml.SafeDumper):
    pass


Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))
OUT.mkdir(exist_ok=True)
shutil.copy(SRC / "_base.yaml", OUT / "_base.yaml")
(OUT / "generalist.yaml").write_text("# Written by evals/make_single.py. Used by the one-agent comparison only.\n" + yaml.dump(rec, Dumper=Dumper, sort_keys=False, width=200, allow_unicode=True))
