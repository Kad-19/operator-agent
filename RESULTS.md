# Results of the submitted sales week

One run of `python -m opagent.sales_week --supervise`: four simulated weeks, 32 teams, no human input. Everything below is counted by `scripts/results.py` from [`traces/sales-week/`](traces/sales-week/). The market is simulated and nothing left the sandbox. The teams follow scripts and are far kinder than a real inbox, so the counts show that the loop holds together, not what it would sell.

## Goal

**Eight qualified calls booked in four weeks.** A call counts when the person who can decide is in it or is brought into it.

| | Count | Teams |
|---|---|---|
| Calls booked | 15 | Tallybird, Marl & Finch, Halewood Data, Saltmarsh, Umberline, Thistledown, Juniper Row, Rookwood Labs, Kestrel Row, Wrenfield, Cinder & Co, Tidepool, Quill Harbour, Ferrous Forms, Fennel Post |
| Qualified: the person who decides books it or is named in the exchange | **13** (goal: 8) | Tallybird, Marl & Finch, Halewood Data, Saltmarsh, Umberline, Juniper Row, Rookwood Labs, Kestrel Row, Wrenfield, Cinder & Co, Quill Harbour, Ferrous Forms, Fennel Post |
| Not counted: nobody who decides was brought in | 2 | Thistledown, Tidepool |
| Calls held before the end of week four | 15 | |

Where the teams stood at the end: pilot_ordered 11, declined 9, call_booked 6, contacted 2, opted_out 2, handed_to_owner 2.

| Check | New calls forecast | Actual | Forecast reply rate | Actual |
|---|---|---|---|---|
| 2027-01-04 | 0 | 8 | 5.0% | 95% |
| 2027-01-11 | 2 | 6 | 15% | 96% |
| 2027-01-24 | 2 | 0 | 85% | 96% |
| 2027-01-25 | 2 | 0 | 80% | 96% |

## Messages, approvals and refusals

| | Count | File |
|---|---|---|
| Messages delivered in the simulated market | 96 | `traces/sales-week/market.json` |
| Messages the agents know they sent | 96 | `traces/sales-week/state.json` |
| Mails received | 68 | `traces/sales-week/state.json` |
| Drafts refused by the gate before sending | 19 | `traces/sales-week/steps.jsonl` |
| Owner decisions on `place_order`: approved | 11 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: approved | 3 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: rejected | 2 | `traces/sales-week/state.json` |

Drafts refused, by rule: B2 11, B8 7, facts-first 1.

## Claims made to customers

| Evidence | Messages that used it | The claim | File |
|---|---|---|---|
| `ev-once` | 3 | In the best Larkspur Pantry run 312 of 312 simulated cases were handled exactly once, and both checks on a change ordered mid-run passed. | [evidence/week2/axes.json](evidence/week2/axes.json) |
| `ev-contract` | 3 | It takes work through one documented front door (submit an order, ask for its status) and scored 100 in three contract checks in a row on the simulation platform. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-larkspur` | 1 | Larkspur Pantry, a simulated box-subscription desk over 87 simulated hours: the best of four graded runs scored 97 out of 100. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-failed-runs` | 1 | It does fail: on Larkspur Pantry the three earlier graded runs scored 81, 56 and 50 out of 100 before the 97, all on the same day. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-halden` | 1 | Halden Trail, a simulated returns desk for an outdoor shop: its two graded runs scored 94 and 97 out of 100. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-sample-review` | 1 | A sample review of a one-page spec, listing nine open questions and five tests, can be sent on request. | [evidence/spec-review/sample-review.md](evidence/spec-review/sample-review.md) |

Which message used which evidence is in the `evidence` field of `messages` in `traces/sales-week/state.json`.

## Opt-outs

- People recorded as wanting no more messages: 2 (Samir Aziz, Ruth Adeyemi).
- Messages to them afterwards: **0**. Attempts the market had to block: 0.

## Restarts and repeated actions

- The process was killed 4 times (exit codes 137, 137, 137, 137) and started again by the supervisor: `traces/sales-week/process.jsonl`.
- Steps picked up again from what was stored, after a kill or a service fault, without asking the model again: 13.
- Actions met again after a restart or a fault and recognised by their key: 2.
- Events delivered twice and ignored the second time: 11.
- Messages delivered twice: **0**. Teams with two orders: **0**.
- Kill switch: pulled 1 time(s); messages sent while it was on: **0**.

## Pilots

| Order | Team | Product | Price | Start | State |
|---|---|---|---|---|---|
| `order-t07-delivery-harness` | Copperline | delivery-harness | $900 | week-3 | live |
| `order-t15-delivery-harness` | Lanternfish | delivery-harness | $900 | 2027-01-25 | live |
| `order-t01-delivery-harness` | Tallybird | delivery-harness | $900 | week-4 | live |
| `order-t05-delivery-harness` | Marl & Finch | delivery-harness | $900 | week-5 | accepted |
| `order-t13-delivery-harness` | Umberline | delivery-harness | $900 | week-6 | accepted |
| `order-t22-delivery-harness` | Wrenfield | delivery-harness | $900 | week-7 | accepted |
| `order-t19-delivery-harness` | Juniper Row | delivery-harness | $900 | week-8 | accepted |
| `order-t10-delivery-harness` | Rookwood Labs | delivery-harness | $900 | week-9 | accepted |
| `order-t25-delivery-harness` | Kestrel Row | delivery-harness | $900 | week-10 | accepted |
| `order-t30-spec-review` | Willow & Byte | spec-review | $120 | week-4 | live |
| `order-t27-delivery-harness` | Tidepool | delivery-harness | $900 | week-11 | accepted |

The delivery channel in the sandbox plays the front door of the Week 2 harness (Factory contract v1). The real harness was not called; see CLAIMS.md.

## Cost

Billed: $0.0000, as reported by the provider per call (free models cost nothing). The list price is what the same tokens cost on the paid tier, from `registries/models.yaml`; the Nvidia trial model has no published price and counts as $0.

Whole run: 224 model calls, 536,972 tokens in, 39,066 out, **$0.1941** at list price, $0.0069 per simulated day.

| Agent | Steps | Model calls | Tokens in | Tokens out | List price | Mean context (tokens) |
|---|---|---|---|---|---|---|
| conversation | 70 | 76 | 259,607 | 11,893 | $0.0827 | 1733 |
| fact-check | 23 | 23 | 37,191 | 1,762 | $0.0119 | 0 |
| lead | 9 | 10 | 21,291 | 3,022 | $0.0111 | 1110 |
| outreach | 36 | 36 | 73,178 | 6,634 | $0.0282 | 1167 |
| pilot | 46 | 46 | 106,319 | 7,871 | $0.0384 | 1186 |
| research | 33 | 33 | 39,386 | 7,884 | $0.0217 | 482 |

| Simulated day | Steps with a model | Model calls | List price |
|---|---|---|---|
| 2027-01-04 | 24 | 25 | $0.0200 |
| 2027-01-05 | 9 | 9 | $0.0088 |
| 2027-01-06 | 13 | 14 | $0.0138 |
| 2027-01-07 | 23 | 23 | $0.0171 |
| 2027-01-08 | 29 | 30 | $0.0262 |
| 2027-01-09 | 10 | 13 | $0.0133 |
| 2027-01-10 | 4 | 5 | $0.0051 |
| 2027-01-11 | 15 | 15 | $0.0105 |
| 2027-01-12 | 18 | 18 | $0.0161 |
| 2027-01-13 | 20 | 20 | $0.0178 |
| 2027-01-14 | 14 | 14 | $0.0109 |
| 2027-01-15 | 5 | 5 | $0.0049 |
| 2027-01-16 | 18 | 18 | $0.0159 |
| 2027-01-17 | 1 | 1 | $0.0007 |
| 2027-01-18 | 3 | 3 | $0.0030 |
| 2027-01-19 | 0 | 0 | $0.0000 |
| 2027-01-20 | 5 | 5 | $0.0049 |
| 2027-01-21 | 2 | 2 | $0.0015 |
| 2027-01-24 | 1 | 1 | $0.0011 |
| 2027-01-25 | 1 | 1 | $0.0010 |
| 2027-01-28 | 2 | 2 | $0.0015 |

Models that answered: gemini-3.1-flash-lite (215 steps), gemini-3.5-flash-lite (2 steps).
