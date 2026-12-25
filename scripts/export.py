"""Copies a finished run into the repository as plain files: python scripts/export.py runs/week traces/sales-week"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml

from opagent.registry import ROOT
from opagent.store import Store

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
for f in ("steps.jsonl", "market.json", "process.jsonl"):
    if (src / f).exists():
        shutil.copy(src / f, dst / f)
s = Store(src / "state.db")
steps = [json.loads(l) for l in open(src / "steps.jsonl")]
off, stop = [], None
for x in steps:
    if x["trigger"]["kind"] == "stop":
        stop = x["time"]
    if x["trigger"]["kind"] == "resume" and stop:
        off.append((stop, x["time"]))
        stop = None
teams = yaml.safe_load((ROOT / "market" / "prospects.yaml").read_text())["teams"]
sent = json.loads((src / "market.json").read_text())["sent"]
out = {t: [dict(r) for r in s.q(f"select * from {t}")] for t in ("events", "ledger", "memory", "approvals", "followups", "messages")}
out.update({k: s.get(k, {}) for k in ("leads", "people", "stages", "orders", "forecasts", "templates")})
out["business"] = {"products": s.get("business")["products"]}
out["goal"] = s.get("business")["owner"]["goal"]
out["market_people"] = [{"id": p["id"], "name": p["name"], "role": p["role"], "decides": bool(p.get("decides")), "team": t["id"]} for t in teams for p in t["people"]]
out["sent_while_stopped"] = sum(1 for m in sent for a, b in off if a <= m["at"] < b)
(dst / "state.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
if (src / "memory").exists() and len(sys.argv) > 3:
    shutil.copytree(src / "memory", sys.argv[3], dirs_exist_ok=True)
