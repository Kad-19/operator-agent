"""Model calls over OpenAI-compatible endpoints: a fallback chain per agent, rate pacing, token and cost accounting."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


class ModelError(Exception):
    pass


def parse_json(text):
    """The first JSON object in the text. Models wrap it in fences or add a sentence."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the answer")
    return json.JSONDecoder(strict=False).raw_decode(text[start:])[0]


class Models:
    def __init__(self, config=None, stopped=lambda: False):
        self.cfg = yaml.safe_load(Path(config or ROOT / "registries" / "models.yaml").read_text())["models"]
        self.last = {}
        self.cool = {}
        self.lock = threading.Lock()
        self.stopped = stopped

    def _pace(self, name):
        gap = 60.0 / self.cfg[name]["rpm"]
        with self.lock:
            at = max(time.time(), self.last.get(name, 0) + gap)
            self.last[name] = at
        time.sleep(max(0, at - time.time()))

    def _call(self, name, messages, max_tokens, temperature, timeout):
        c = self.cfg[name]
        body = {"model": c["model"], "messages": messages, "max_tokens": max_tokens, "temperature": temperature, **c.get("extra", {})}
        req = urllib.request.Request(c["base_url"] + "/chat/completions", json.dumps(body).encode(),
                                     {"Authorization": "Bearer " + os.environ.get(c["key_env"], ""), "Content-Type": "application/json",
                                      "User-Agent": "operator-agent"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
        u = d.get("usage", {})
        return d["choices"][0]["message"].get("content") or "", u.get("prompt_tokens", 0), max(u.get("completion_tokens", 0), u.get("total_tokens", 0) - u.get("prompt_tokens", 0))

    def ask_json(self, chain, system, user, max_tokens=1200, temperature=0.2, check=None, budget_s=75):
        """Goes through the chain; if every model is only busy, waits and goes through it once or twice more within the time budget."""
        end = time.time() + budget_s
        while True:
            try:
                return self._chain(chain, system, user, max_tokens, temperature, check, end - time.time())
            except ModelError as e:
                busy = max(5, min(self.cool.get(n, 0) for n in chain) - time.time()) + 1
                if self.stopped() or "bad answer" in str(e) or time.time() + busy > end - 10:
                    raise
                time.sleep(busy)

    def _chain(self, chain, system, user, max_tokens, temperature, check, budget_s):
        """Returns (object, meta). Tries each model in the chain; a bad answer is retried once with the error shown."""
        errors, tin, tout, cost, calls, t0 = [], 0, 0, 0.0, 0, time.time()
        for name in chain:
            if time.time() < self.cool.get(name, 0):
                errors.append(f"{name}: cooling down")
                continue
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            for attempt in range(2):
                left = budget_s - (time.time() - t0)
                if left < 3:
                    raise ModelError("out of time: " + "; ".join(errors))
                if self.stopped():
                    raise ModelError("stopped")
                self._pace(name)
                try:
                    text, i, o = self._call(name, msgs, max_tokens, temperature, min(left, self.cfg[name].get("timeout_s", 60)))
                except urllib.error.HTTPError as e:
                    detail = " ".join(e.read().decode("utf-8", "replace").split())
                    errors.append(f"{name}: HTTP {e.code} {(re.search(r"limit: .{0,120}|quotaId.{0,80}", detail) or [detail[:160]])[0]}")
                    if e.code == 429:
                        self.cool[name] = time.time() + (3600 if "PerDay" in detail or "per day" in detail.lower() else 30)
                    break
                except Exception as e:  # timeout or network: try the next model
                    errors.append(f"{name}: {type(e).__name__}")
                    break
                calls += 1
                tin, tout = tin + i, tout + o
                p = self.cfg[name]["list_price_per_m"]
                cost += (i * p["in"] + o * p["out"]) / 1e6
                try:
                    obj = parse_json(text)
                    if check:
                        check(obj)
                    return obj, {"model": self.cfg[name]["model"], "tokens_in": tin, "tokens_out": tout, "list_cost_usd": round(cost, 6),
                                 "billed_usd": 0.0, "calls": calls, "seconds": round(time.time() - t0, 2), "errors": errors}
                except Exception as e:
                    errors.append(f"{name}: bad answer: {str(e)[:160]}")
                    msgs += [{"role": "assistant", "content": text[:4000]},
                             {"role": "user", "content": f"That answer was not usable: {str(e)[:300]}. Send only the corrected JSON object."}]
        raise ModelError("; ".join(errors) or "no model available")
