"""Runs eval cases, each k times, and writes one JSON line per try.

    python -m evals.run --version v3 --out evals/results/v3.jsonl [--only a,b] [--k 5] [--fixes both] [--agents <folder>]
"""
import argparse
import json
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from opagent.models import Models
from opagent.registry import Business, load_agents
from opagent.runtime import Runtime
from opagent.sandbox import Sandbox

from .cases import CASES, Bench


def one(name, k, version, agents, models, fix_on, keep):
    c = CASES[name]
    folder = Path(tempfile.mkdtemp(prefix=f"eval-{name}-"))
    fixes = {c["fix"]: fix_on} if c["fix"] else {}
    market = Sandbox(folder / "market.json", None, Bench.owner(**c["owner"]))
    rt = Runtime(folder, market, business=Business.from_files(), agents=agents, models=models, fixes=fixes, step_budget_s=240)
    t = time.time()
    try:
        problems = c["run"](Bench(rt, market))
    except Exception as e:
        problems = [f"error: {type(e).__name__}: {e}"]
    steps = [json.loads(l) for l in (folder / "steps.jsonl").read_text().splitlines()] if (folder / "steps.jsonl").exists() else []
    failed = [s["reason"] for s in steps if s["reason"].startswith("kept for a later try")]
    paid = [s["cost"] for s in steps if s["cost"]]
    rec = {"case": name, "origin": c["origin"], "version": version, "fix": c["fix"], "fix_on": fix_on if c["fix"] else None, "try": k, "pass": not problems, "problems": problems,
           "model_unavailable": bool(failed) or None, "steps": len(steps), "model_calls": sum(x["calls"] for x in paid), "tokens_in": sum(x["tokens_in"] for x in paid), "tokens_out": sum(x["tokens_out"] for x in paid),
           "list_cost_usd": round(sum(x["list_cost_usd"] for x in paid), 6), "seconds": round(time.time() - t, 1), "models": sorted({s["model"] for s in steps if s["model"]}), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if keep and steps:
        d = Path(keep) / f"{version}-{name}-{'on' if fix_on else 'off'}-{k}.jsonl"
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(folder / "steps.jsonl", d)
    shutil.rmtree(folder)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only")
    ap.add_argument("--skip", default="")
    ap.add_argument("--k", type=int)
    ap.add_argument("--fixes", choices=["on", "off", "both"], default="on")
    ap.add_argument("--agents")
    ap.add_argument("--chain", help="use these models only, for example qwen")
    ap.add_argument("--rpm", type=int, help="fewer calls per minute, when two runs share a key")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--keep", help="folder for the traces of each try")
    a = ap.parse_args()
    agents, models, lock = load_agents(a.agents), Models(), threading.Lock()
    if a.rpm:
        for c in models.cfg.values():
            c["rpm"] = min(c["rpm"], a.rpm)
    if a.chain:
        for x in agents.values():
            x["model"]["chain"] = a.chain.split(",")
    names = a.only.split(",") if a.only else [n for n in CASES if n not in a.skip.split(",")]
    jobs = []
    for n in names:
        for on in {"on": [True], "off": [False], "both": [False, True]}[a.fixes]:
            if on or CASES[n]["fix"]:
                jobs += [(n, i + 1, on) for i in range(a.k or CASES[n]["k"])]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    if Path(a.out).exists():  # tries that are already in the file are kept, so an interrupted run can go on
        old = [json.loads(line) for line in open(a.out)]
        done = {(r["case"], r["try"], r["fix_on"] is not False) for r in old if r["version"] == a.version}
        jobs = [j for j in jobs if j not in done]

    def go(j):
        for _ in range(3):  # a try in which no model answered says nothing about the agents and is run again
            r = one(j[0], j[1], a.version, agents, models, j[2], a.keep)
            if not r["model_unavailable"] or j[0] in ("waiting-then-gone",):
                break
            time.sleep(20)
        with lock, open(a.out, "a") as f:
            f.write(json.dumps(r) + "\n")
        print("PASS" if r["pass"] else "FAIL", j, r["problems"], r["seconds"], r["models"], flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(go, jobs))


if __name__ == "__main__":
    main()
