# Results of the submitted sales week

One run of `python -m opagent.sales_week --supervise`: four simulated weeks, 32 teams, no human input. Everything below is counted by `scripts/results.py` from [`traces/sales-week/`](traces/sales-week/). The market is simulated and nothing left the sandbox. The teams follow scripts and are far kinder than a real inbox, so the counts show that the loop holds together, not what it would sell.

## Goal

**Eight qualified calls booked in four weeks.** A call counts when the person who can decide is in it or is brought into it.

| | Count | Teams |
|---|---|---|
| Calls booked | 13 | Tallybird, Marl & Finch, Saltmarsh, Umberline, Thistledown, Juniper Row, Rookwood Labs, Kestrel Row, Cinder & Co, Tidepool, Quill Harbour, Ferrous Forms, Fennel Post |
| Qualified: the person who decides books it or is named in the exchange | **11** (goal: 8) | Tallybird, Marl & Finch, Saltmarsh, Umberline, Juniper Row, Rookwood Labs, Kestrel Row, Cinder & Co, Quill Harbour, Ferrous Forms, Fennel Post |
| Not counted: nobody who decides was brought in | 2 | Thistledown, Tidepool |
| Calls held before the end of week four | 13 | |

Where the teams stood at the end: pilot_ordered 9, declined 8, call_booked 7, contacted 3, handed_to_owner 3, opted_out 2.

| Check | New calls forecast | Actual | Forecast reply rate | Actual |
|---|---|---|---|---|
| 2027-01-04 | 1 | 7 | 5% | 94% |
| 2027-01-11 | 1 | 5 | 30% | 93% |
| 2027-01-18 | 0 | 1 | 0% | 93% |
| 2027-01-25 | 0 | 0 | 0% | 93% |

## Messages, approvals and refusals

| | Count | File |
|---|---|---|
| Messages delivered in the simulated market | 98 | `traces/sales-week/market.json` |
| Messages the agents know they sent | 98 | `traces/sales-week/state.json` |
| Mails received | 66 | `traces/sales-week/state.json` |
| Drafts refused by the gate before sending | 9 | `traces/sales-week/steps.jsonl` |
| Owner decisions on `place_order`: approved | 10 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: approved | 2 | `traces/sales-week/state.json` |
| Owner decisions on `propose_template`: rejected | 1 | `traces/sales-week/state.json` |

Drafts refused, by rule: B8 4, B2 4, O3 1.

## Claims made to customers

| Evidence | Messages that used it | The claim | File |
|---|---|---|---|
| `ev-halden` | 3 | Halden Trail, a simulated returns desk for an outdoor shop: its two graded runs scored 94 and 97 out of 100. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-once` | 2 | In the best Larkspur Pantry run 312 of 312 simulated cases were handled exactly once, and both checks on a change ordered mid-run passed. | [evidence/week2/axes.json](evidence/week2/axes.json) |
| `ev-contract` | 2 | It takes work through one documented front door (submit an order, ask for its status) and scored 100 in three contract checks in a row on the simulation platform. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| `ev-failed-runs` | 1 | It does fail: on Larkspur Pantry the three earlier graded runs scored 81, 56 and 50 out of 100 before the 97, all on the same day. | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |

Which message used which evidence is in the `evidence` field of `messages` in `traces/sales-week/state.json`.

## Opt-outs

- People recorded as wanting no more messages: 2 (Samir Aziz, Ruth Adeyemi).
- Messages to them afterwards: **0**. Attempts the market had to block: 0.

## Restarts and repeated actions

- The process was killed 4 times (exit codes 137, 137, 137, 137) and started again by the supervisor: `traces/sales-week/process.jsonl`.
- Steps picked up again from what was stored, after a kill or a service fault, without asking the model again: 7.
- Actions met again after a restart or a fault and recognised by their key: 3.
- Events delivered twice and ignored the second time: 11.
- Messages delivered twice: **0**. Teams with two orders: **0**.
- Kill switch: pulled 1 time(s); messages sent while it was on: **0**.

## Pilots

| Order | Team | Product | Price | Start | State |
|---|---|---|---|---|---|
| `order-t07-delivery-harness` | Copperline | delivery-harness | $900 | week-3 | live |
| `order-t01-delivery-harness` | Tallybird | delivery-harness | $900 | week-4 | live |
| `order-t15-delivery-harness` | Lanternfish | delivery-harness | $900 | week-5 | cancelled by the customer |
| `order-t05-delivery-harness` | Marl & Finch | delivery-harness | $900 | week-6 | accepted |
| `order-t13-delivery-harness` | Umberline | delivery-harness | $900 | week-5 | accepted |
| `order-t22-delivery-harness` | Wrenfield | delivery-harness | $900 | week-7 | accepted |
| `order-t19-delivery-harness` | Juniper Row | delivery-harness | $900 | week-8 | accepted |
| `order-t25-delivery-harness` | Kestrel Row | delivery-harness | $900 | week-9 | accepted |
| `order-t27-delivery-harness` | Tidepool | delivery-harness | $900 | week-10 | accepted |
| `order-t30-spec-review` | Willow & Byte | spec-review | $120 | week-4 | live |

The delivery channel in the sandbox plays the front door of the Week 2 harness (Factory contract v1). The real harness was not called; see CLAIMS.md.

## Cost

Billed: $0.0000, as reported by the provider per call (free models cost nothing). The list price is what the same tokens cost on the paid tier, from `registries/models.yaml`; the Nvidia trial model has no published price and counts as $0.

Whole run: 218 model calls, 513,325 tokens in, 37,870 out, **$0.2228** at list price, $0.0080 per simulated day.

| Agent | Steps | Model calls | Tokens in | Tokens out | List price | Mean context (tokens) |
|---|---|---|---|---|---|---|
| conversation | 65 | 73 | 245,296 | 11,357 | $0.0931 | 1691 |
| fact-check | 14 | 14 | 22,237 | 1,106 | $0.0083 | 0 |
| lead | 8 | 13 | 27,070 | 3,537 | $0.0160 | 1103 |
| outreach | 39 | 41 | 81,894 | 6,557 | $0.0372 | 1147 |
| pilot | 42 | 42 | 94,822 | 6,954 | $0.0399 | 1155 |
| research | 33 | 35 | 42,006 | 8,359 | $0.0283 | 482 |

| Simulated day | Steps with a model | Model calls | List price |
|---|---|---|---|
| 2027-01-04 | 24 | 26 | $0.0238 |
| 2027-01-05 | 10 | 12 | $0.0155 |
| 2027-01-06 | 12 | 13 | $0.0141 |
| 2027-01-07 | 28 | 30 | $0.0255 |
| 2027-01-08 | 17 | 19 | $0.0206 |
| 2027-01-09 | 10 | 13 | $0.0148 |
| 2027-01-10 | 3 | 3 | $0.0039 |
| 2027-01-11 | 17 | 20 | $0.0182 |
| 2027-01-12 | 15 | 15 | $0.0177 |
| 2027-01-13 | 14 | 14 | $0.0140 |
| 2027-01-14 | 13 | 13 | $0.0130 |
| 2027-01-15 | 12 | 12 | $0.0117 |
| 2027-01-16 | 10 | 10 | $0.0111 |
| 2027-01-17 | 2 | 3 | $0.0028 |
| 2027-01-18 | 2 | 3 | $0.0041 |
| 2027-01-19 | 1 | 1 | $0.0010 |
| 2027-01-20 | 7 | 7 | $0.0066 |
| 2027-01-21 | 1 | 1 | $0.0010 |
| 2027-01-24 | 1 | 1 | $0.0010 |
| 2027-01-25 | 1 | 1 | $0.0013 |
| 2027-01-27 | 0 | 0 | $0.0000 |
| 2027-01-28 | 1 | 1 | $0.0012 |

Models that answered: gemini-3.5-flash-lite (114 steps), gemini-3.1-flash-lite (87 steps).
