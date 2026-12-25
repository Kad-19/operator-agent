"""Copies one Market Week run into the repository without its session token: python scripts/export_market.py <run id> traces/market-week"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from opagent.registry import ROOT

src, dst = ROOT / "runs" / "simhours" / sys.argv[1], Path(sys.argv[2]) / sys.argv[1]
world = json.loads((src / "session.json").read_text())["world"]
secrets = {v for k, v in world.items() if isinstance(v, str) and ("token" in k or "secret" in k or "inbound" in k)}
secrets |= {p.read_text().strip() for p in Path.home().glob(".secrets/*") if p.is_file()}
dst.mkdir(parents=True, exist_ok=True)
for f in ("steps.jsonl", "world_calls.jsonl"):
    text = (src / f).read_text()
    if any(s in text for s in secrets):
        sys.exit(f"{f} holds a secret; nothing more was copied")
    for line in text.splitlines():
        json.loads(line)
    shutil.copy(src / f, dst / f)
print(dst, [p.name for p in dst.iterdir()])
