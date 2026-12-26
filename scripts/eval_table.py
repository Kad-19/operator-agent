"""Writes evals/RESULTS.md and evals/FAILURES.md from evals/results/*.jsonl."""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from evals.cases import CASES
from opagent.registry import ROOT

rows = [dict(json.loads(l), file=f.name) for f in sorted((ROOT / "evals" / "results").glob("*.jsonl")) for l in open(f)]
lost = [r for r in rows if r["model_unavailable"] and r["case"] != "waiting-then-gone"]
rows = [r for r in rows if r not in lost]
versions = list(dict.fromkeys(r["version"] for r in rows))
about = json.loads((ROOT / "evals" / "versions.json").read_text())
versions.sort(key=lambda v: list(about).index(v) if v in about else 99)


def cell(v, c, on=True):
    r = [x for x in rows if x["version"] == v and x["case"] == c and (x["fix_on"] is not False) == on]
    if not r:
        return "-"
    ok = sum(x["pass"] for x in r)
    return f"{ok}/{len(r)}" + (" ✓" if ok == len(r) else "")


L = ["# Eval results", "", "Written by `scripts/eval_table.py` from the files in `evals/results/`. A cell is *tries passed / tries made*; ✓ means every try passed (pass^k). Checks are code that looks at the state left behind, never a model's opinion.", "",
     "| Version | What it is | Tries | Passed | Cases that passed every time | List price |", "|---|---|---|---|---|---|"]
for v in versions:
    r = [x for x in rows if x["version"] == v and x["fix_on"] is not False]
    by = collections.defaultdict(list)
    for x in r:
        by[x["case"]].append(x["pass"])
    L.append(f"| `{v}` | {about.get(v, '')} | {len(r)} | {sum(x['pass'] for x in r)} ({100 * sum(x['pass'] for x in r) // max(1, len(r))}%) | {sum(all(p) for p in by.values())} of {len(by)} | ${sum(x['list_cost_usd'] for x in r):.4f} |")
L += ["", "| Case | From | " + " | ".join(f"`{v}`" for v in versions) + " |", "|---|---|" + "---|" * len(versions)]
for c, d in CASES.items():
    L.append(f"| [{c}](cases.py) | {d['origin']} | " + " | ".join(cell(v, c) for v in versions) + " |")
L += ["", "## What each case does", ""] + [f"- **{c}:** {' '.join(d['doc'].split())}" for c, d in CASES.items()]
L += ["", f"Tries in which no model answered (free-tier limits) say nothing about the agents and are left out of the table: {len(lost)}. They stay in the files."]
L += ["", "## Tries that failed", ""]
for r in rows:
    if not r["pass"] and r["fix_on"] is not False:
        L.append(f"- `{r['version']}` {r['case']} try {r['try']}: {'; '.join(r['problems'])[:260]}")
(ROOT / "evals" / "RESULTS.md").write_text("\n".join(L) + "\n")

text = (ROOT / "evals" / "failures.template.md").read_text()
best = [v for v in versions if any(r["version"] == v and r["fix_on"] is False for r in rows)][-1]
for c, d in CASES.items():
    if d["fix"]:
        bad = next((r["problems"][0] for r in rows if r["version"] == best and r["case"] == c and r["fix_on"] is False and r["problems"]), "no failure seen")
        text = text.replace("{{" + c + "}}", f"| Without the fix | With the fix |\n|---|---|\n| {cell(best, c, False)} passed. Example: {' '.join(bad.split())[:200]} | {cell(best, c)} passed |")
(ROOT / "evals" / "FAILURES.md").write_text(text.replace("{{version}}", best))
print("\n".join(L[:12 + len(CASES)]))
