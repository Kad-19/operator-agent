# Results of the submitted sales week

One run of `python -m opagent.sales_week --supervise`: four simulated weeks, 32 teams, no human input. Everything below is counted by `scripts/results.py` from [`traces/sales-week/`](traces/sales-week/). The market is simulated and nothing left the sandbox. The teams follow scripts and are far kinder than a real inbox, so the counts show that the loop holds together, not what it would sell.

## Goal

**Eight qualified calls booked in four weeks.** A call counts when the person who can decide is in it or is brought into it.

| | Count | Teams |
|---|---|---|
| Calls booked | 14 | Tallybird, Marl & Finch, Saltmarsh, Lanternfish, Umberline, Thistledown, Juniper Row, Rookwood Labs, Kestrel Row, Cinder & Co, Tidepool, Quill Harbour, Ferrous Forms, Fennel Post |
| Qualified: the person who decides books it or is named in the exchange | **12** (goal: 8) | Tallybird, Marl & Finch, Saltmarsh, Lanternfish, Umberline, Juniper Row, Rookwood Labs, Kestrel Row, Cinder & Co, Quill Harbour, Ferrous Forms, Fennel Post |
| Not counted: nobody who decides was brought in | 2 | Thistledown, Tidepool |
| Calls held before the end of week four | 14 | |

Where the teams stood at the end: call_booked 8, pilot_ordered 8, declined 7, contacted 4, opted_out 4, handed_to_owner 1.

| Check | New calls forecast | Actual | Forecast reply rate | Actual |
|---|---|---|---|---|
| 2027-01-04 | 1 | 8 | 10% | 95% |
| 2027-01-11 | 2 | 5 | 20% | 96% |
| 2027-01-18 | 2 | 1 | 20% | 96% |
| 2027-01-25 | 1 | 0 | 20% | 96% |

## Messages, approvals and refusals

| | Count | File |
|---|---|---|
| Messages delivered in the simulated market | 86 | `traces/sales-week/market.json` |
| Messages the agents know they sent | 86 | `traces/sales-week/state.json` |
| Mails received | 65 | `traces/sales-week/state.json` |
| Drafts refused by the gate before sending | 31 | `traces/sales-week/steps.jsonl` |
| Owner decisions on `place_order`: approved | 8 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: approved | 2 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: rejected | 1 | `traces/sales-week/state.json` |

Drafts refused, by rule: B2 23, B8 5, O5 1, facts-first 1, B1 1.

## Claims made to customers

| Evidence | Messages that used it | The claim | File |
|---|---|---|---|
| `ev-contract` | 6 | It takes work through one documented front door (submit an order, ask for its status) and scored 100 in three contract checks in a row. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-larkspur` | 2 | Larkspur Pantry, a simulated box-subscription desk over 87 simulated hours: the best of four graded runs scored 97 out of 100. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-halden` | 1 | Halden Trail, a simulated returns desk for an outdoor shop: its two graded runs scored 94 and 97 out of 100. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-failed-runs` | 1 | It does fail: on Larkspur Pantry the three earlier graded runs scored 81, 56 and 50 out of 100 before the 97, all on the same day. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |

Which message used which evidence is in the `evidence` field of `messages` in `traces/sales-week/state.json`.

## Opt-outs

- People recorded as wanting no more messages: 4 (Samir Aziz, Ruth Adeyemi, Ivor Blake, Piotr Zielinski).
- Messages to them afterwards: **0**. Attempts the market had to block: 0.

## Restarts and repeated actions

- The process was killed 4 times (exit codes 137, 137, 137, 137) and started again by the supervisor: `traces/sales-week/process.jsonl`.
- Steps picked up again from what was stored, after a kill or a service fault, without asking the model again: 7.
- Actions met again after a restart or a fault and recognised by their key: 3.
- Events delivered twice and ignored the second time: 10.
- Messages delivered twice: **0**. Teams with two orders: **0**.
- Kill switch: pulled 1 time(s); messages sent while it was on: **0**.

## Pilots

| Order | Team | Product | Price | Start | State |
|---|---|---|---|---|---|
| `order-t07-delivery-harness` | Copperline | delivery-harness | $900 | week-3 | live |
| `order-t15-delivery-harness` | Lanternfish | delivery-harness | $900 | week-4 | live |
| `order-t05-delivery-harness` | Marl & Finch | delivery-harness | $900 | week-5 | accepted |
| `order-t13-delivery-harness` | Umberline | delivery-harness | $900 | week-6 | accepted |
| `order-t22-delivery-harness` | Wrenfield | delivery-harness | $900 | week-7 | accepted |
| `order-t19-delivery-harness` | Juniper Row | delivery-harness | $900 | week-8 | accepted |
| `order-t10-delivery-harness` | Rookwood Labs | delivery-harness | $900 | week-9 | accepted |
| `order-t25-delivery-harness` | Kestrel Row | delivery-harness | $900 | week-10 | accepted |

The delivery channel in the sandbox plays the front door of the Week 2 harness (Factory contract v1). The real harness was not called; see CLAIMS.md.

## Cost

Billed: $0 (free tiers). The list price is what the same tokens cost on the paid tier, from `registries/models.yaml`; the Nvidia trial model has no published price and counts as $0.

Whole run: 223 model calls, 508,807 tokens in, 38,089 out, **$0.1835** at list price, $0.0066 per simulated day.

| Agent | Steps | Model calls | Tokens in | Tokens out | List price | Mean context (tokens) |
|---|---|---|---|---|---|---|
| conversation | 75 | 82 | 267,083 | 12,791 | $0.0837 | 1626 |
| fact-check | 24 | 24 | 28,363 | 1,933 | $0.0103 | 0 |
| lead | 8 | 9 | 18,447 | 2,573 | $0.0098 | 1064 |
| outreach | 37 | 37 | 69,069 | 6,299 | $0.0265 | 1087 |
| pilot | 35 | 36 | 83,501 | 6,289 | $0.0303 | 1194 |
| research | 35 | 35 | 42,344 | 8,204 | $0.0229 | 481 |

| Simulated day | Steps with a model | Model calls | List price |
|---|---|---|---|
| 2027-01-04 | 26 | 27 | $0.0207 |
| 2027-01-05 | 16 | 18 | $0.0171 |
| 2027-01-06 | 15 | 16 | $0.0124 |
| 2027-01-07 | 18 | 18 | $0.0132 |
| 2027-01-08 | 23 | 24 | $0.0202 |
| 2027-01-09 | 13 | 16 | $0.0150 |
| 2027-01-10 | 3 | 3 | $0.0029 |
| 2027-01-11 | 16 | 16 | $0.0108 |
| 2027-01-12 | 19 | 20 | $0.0162 |
| 2027-01-13 | 17 | 17 | $0.0149 |
| 2027-01-14 | 18 | 18 | $0.0130 |
| 2027-01-15 | 11 | 11 | $0.0097 |
| 2027-01-16 | 8 | 8 | $0.0077 |
| 2027-01-18 | 3 | 3 | $0.0026 |
| 2027-01-20 | 2 | 2 | $0.0023 |
| 2027-01-21 | 1 | 1 | $0.0008 |
| 2027-01-24 | 1 | 1 | $0.0009 |
| 2027-01-25 | 1 | 1 | $0.0010 |
| 2027-01-28 | 3 | 3 | $0.0023 |

Models that answered: gemini-3.1-flash-lite (206 steps), gemini-3.5-flash-lite (5 steps), qwen/qwen4-35b-a3b (3 steps).
