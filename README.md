# Operator agent

A small sales team made of agents. It works for one owner, inside the owner's rules, for a four-week cycle: finds out which teams fit, writes to them, answers, books calls, places pilot orders and reports. The product it sells is the Week 2 delivery harness. The market is simulated; nothing here can send a real message.

| Read | For |
|---|---|
| [RESULTS.md](RESULTS.md) | what the submitted sales week did, in numbers |
| [CLAIMS.md](CLAIMS.md) | every claim with its file, the known gaps, a note to the owner |
| [ARCHITECTURE.md](ARCHITECTURE.md) | agents, loop, persistence, policy, how it grows |
| [CONTEXT.md](CONTEXT.md) | what each agent sees and what is kept from it |
| [AUTONOMY.md](AUTONOMY.md) | what it does alone, what waits, what it never does |
| [evals/FAILURES.md](evals/FAILURES.md) | the six interim failures, before and after their fix |
| [OFFER.md](OFFER.md), [RULES.md](RULES.md) | the offer and the rules, written from the registry |

## Run it

Python 3.11 or newer, and one free Gemini key. The OpenRouter key (paid, a few cents per run) and the Nvidia key (last fallback) are optional.

```bash
pip install -r requirements.txt
export Gemini_Key=...        # Google AI Studio, free tier
export OpenRouter_Key=...    # optional, paid; stops at the cap in registries/models.yaml
export Nvidia_Key=...        # optional
python -m pytest -q tests    # no key needed, a few seconds
```

**The sales week** (four simulated weeks, about 30 minutes of real time on the free tier):

```bash
python -m opagent.sales_week --out runs/week --supervise
```

The run includes four planned process kills, duplicate events, a mail outage, a calendar outage and the owner's kill switch. If you kill it yourself, start the same command again; it goes on where it stopped. Then:

```bash
python scripts/show.py runs/week                      # read every step
python scripts/export.py runs/week traces/my-week     # plain files
python scripts/results.py traces/my-week              # writes RESULTS.md
```

**The evals:**

```bash
python -m evals.run --version mine --out evals/results/mine.jsonl --fixes both
python scripts/eval_table.py
```

**The Market Week in Sim Hours:** put the relay key in `~/.secrets/relay_key`, start `python -m opagent.simhours`, then start a run on the platform.

## What is where

- `registries/` the owner, products, rules, agents, skills, channels and models, with their schemas. Start here to change something.
- `opagent/` the system: about 2850 lines of Python, no agent framework.
- `market/` 32 simulated teams and the owner's script. `memory/` what the system remembered at the end of each week. `traces/` every step of the submitted week and of the Market Week runs. `evals/` cases, results and the one-agent comparison. `evidence/` the files behind the claims.

## Models

The free tiers of `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` and `gemini-3-flash-preview`; then `gemini-3.5-flash-lite` through OpenRouter, which is paid and stops at a total of $2; then `gemma-4-31b-it` and `qwen/qwen4-35b-a3b`, also free. Until 26 December 13:40 (Amman) the paid route came first. `registries/models.yaml` holds the prices and the stop, `runs/spend.jsonl` what each call cost. To use free models only, set `OPAGENT_FREE_ONLY=1`.

## Credits

- **Mine (Kidus, Kad-19), built with Claude Code as the coding assistant:** everything in this repository. No third-party source code is copied in.
- **Used as libraries:** PyYAML, jsonschema, pytest.
- **From the course (10 Academy):** the brief, Factory contract v1, the operator contract and the Sim Hours platform with its Market Week world.
- **From my earlier weeks:** the interim world "Harness for Hire" gave the owner, the first four teams and the six failures; the Week 2 harness is the product, with its Sim Hours grades as evidence ([repository](https://github.com/Kad-19/halden-harness)).
- **Ideas:** intent and done records follow the transactional outbox pattern; action keys follow Stripe's idempotent requests.
