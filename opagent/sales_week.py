"""Runs the four-week sales cycle in the simulated market.

    python -m opagent.sales_week --out runs/week --supervise

With --supervise the work runs in a child process. When the crash plan kills it, the parent starts it again and it
goes on from its checkpoint. Without the flag it runs here, once.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

from .registry import ROOT, Business
from .runtime import Runtime, iso, parse
from .sandbox import START, Sandbox

from datetime import timedelta


def build(out, models=None, fixes=None, agents=None, prospects=None, owner=None, business=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    market = Sandbox(out / "market.json", prospects, owner)
    rt = Runtime(out, market, business=business or Business.from_files(), agents=agents, models=models, fixes=fixes, step_budget_s=150)
    return market, rt


def run(market, rt, days=28, progress=None, heartbeat_days=7):
    """One loop: hand over the next event of the market, or let the heartbeat pass, whichever comes first."""
    end = iso(parse(START) + timedelta(days=days))
    s = rt.store
    if not s.get("begun"):
        rt.now = START
        plan = [{**c} for c in market.owner.get("crashes", [])]
        s.set("crash_plan", plan)
        s.set("forecast_start", True)
        s.add_event("session-start", "session.start", {"note": "First day of a four-week cycle. Propose templates, ask the owner's people about unwritten rules, set the plan, make a forecast for the first week."}, START)
        s.set("heartbeat", START)
        s.set("begun", True)
    rt.tick(rt.now, heartbeat_days)
    every = (market.owner.get("duplicates") or {}).get("every", 0)
    while True:
        beat = s.get("next_beat") or iso(parse(START) + timedelta(hours=6))
        e = market.next()
        t_event = iso(parse(START) + timedelta(hours=e[0])) if e else "9999"
        if min(t_event, beat) >= end:
            break
        if beat <= t_event:
            market.d["now"] = max(market.d["now"], beat)
            rt.tick(beat, heartbeat_days)
            s.set("next_beat", iso(parse(beat) + timedelta(hours=6)))
            week = int((parse(beat) - parse(START)).total_seconds() // (7 * 86400))
            if week and not s.get(f"snap{week}"):
                snapshot(rt, week)
        else:
            ev = market.pop()
            if ev["kind"] == "_stop":
                rt.now = ev["time"]
                rt.stop(ev["payload"]["reason"])
            elif ev["kind"] == "_resume":
                rt.now = ev["time"]
                rt.resume()
            elif ev["kind"].startswith("_"):
                market.internal(ev)
            else:
                rt.deliver(ev["id"], ev["kind"], ev["payload"], ev["time"])
                n = s.get("delivered", 0) + 1
                s.set("delivered", n)
                if every and n % every == 0:
                    rt.deliver(ev["id"], ev["kind"], ev["payload"], ev["time"])
            market.ack()
        if progress:
            progress(rt)
    rt.now = end
    rt.score_forecast()
    if days == 28:
        snapshot(rt, 4)


def snapshot(rt, week):
    folder = rt.folder / "memory" / f"week-{week}"
    folder.mkdir(parents=True, exist_ok=True)
    for scope, rows in rt.store.snapshot().items():
        (folder / f"{scope}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    rt.store.set(f"snap{week}", rt.now)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/week")
    ap.add_argument("--days", type=int, default=28)
    ap.add_argument("--supervise", action="store_true")
    ap.add_argument("--no-crashes", action="store_true")
    a = ap.parse_args()
    if a.supervise:
        log = Path(a.out)
        log.mkdir(parents=True, exist_ok=True)
        n = 0
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        while True:
            t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            code = subprocess.call([sys.executable, "-m", "opagent.sales_week", "--out", a.out, "--days", str(a.days)] + (["--no-crashes"] if a.no_crashes else []))
            with open(log / "process.jsonl", "a") as f:
                f.write(json.dumps({"started": t, "ended": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "exit_code": code, "commit": commit}) + "\n")
            n += 1
            if code == 0 or n > 20:
                sys.exit(code)
    owner = yaml.safe_load((ROOT / "market" / "owner_script.yaml").read_text())
    if a.no_crashes:
        owner["crashes"] = []
    market, rt = build(a.out, owner=owner)
    last = [""]

    def show(rt):
        if rt.now[:10] != last[0]:
            last[0] = rt.now[:10]
            print(rt.now, json.dumps({k: v for k, v in sorted(count(rt).items())}), flush=True)
    run(market, rt, a.days, show)


def count(rt):
    c = {}
    for v in rt.store.get("stages", {}).values():
        c[v] = c.get(v, 0) + 1
    return c


if __name__ == "__main__":
    main()
