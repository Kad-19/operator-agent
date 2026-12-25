"""Readable view of a run's trace: python scripts/show.py <run folder> [first step]"""
import json, sys
for l in open(sys.argv[1] + "/steps.jsonl"):
    r = json.loads(l)
    if r["n"] < int(sys.argv[2]) if len(sys.argv) > 2 else False: continue
    print(f"{r['n']} {r['time']} {r['trigger']['kind']}({r['trigger']['id'][-28:]}) {r['agent']} {r['model'] or ''} | {r['reason'][:260]}", *(r["model_errors"] or []))
    for a in r["actions"]:
        args = {k: v for k, v in (a.get("args") or {}).items() if not k.startswith("_")}
        print("    ", a["tool"], a["outcome"], a.get("rule", ""), json.dumps(args, ensure_ascii=False)[:420], "=>", (a.get("why") or "")[:160], json.dumps(a.get("result"))[:300])
