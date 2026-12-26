# Architecture

```
 events: mail, new team, owner's decision or change, delivery update, due follow-up, weekly check
        │
        ▼
 inbox (SQLite) ──► runtime ──► one agent ──► gate ──► ledger ──► last door ──► market / Sim Hours / delivery channel
   by event id      code first   record +      act         intent,    kill switch
   once             (opt-outs,   context       act_tell    then done
                    duplicates)                wait ──► owner ──► back to the inbox
                                               never ──► told to the agent, once more
        └──────────── every step is written to steps.jsonl ────────────┘
```

**One loop, records for the rest.** `opagent/executor.py` runs every agent the same way: load the record, build the context, ask the model, save the answer, pass each action through the gate, act once, trace. What makes an agent is a YAML record: role, tools with a tier each, context recipe, memory rights, triggers, budgets. No agent framework is used.

## Agents

| Agent | Role | Tools beyond `remember` | Hands on to |
|---|---|---|---|
| lead | plans toward the goal, forecasts, reports | propose_template (waits), set_plan, forecast, report_owner, ask | all, through the plan |
| research | decides fit, finds one true observation | delegate, set_stage | outreach |
| outreach | first message and follow-ups | send_message | nobody |
| conversation | answers a person | send_message, book_call, request_discount, record_opt_out, record_inbound, hand_off, forget, schedule_followup, cancel_order, set_stage, delegate | pilot, owner |
| pilot | one order per yes, keeps the customer informed | quote, place_order (waits), send_message, hand_off | delivery channel |
| growth | public posts, where a market has channels | publish_post | nobody |

Records inherit from `_base` and `prospect-facing`. The `always` list of the base is locked: a record that tries to change it is refused at load.

**How work moves.** Only through the inbox. `delegate` writes an event with a team, a person, a product and one task; the next agent starts from that and its own context. Agents never read each other's prompts. A record's `finish_with` says which action ends an event, so a team cannot fall between two agents.

## One agent or several

I built both and ran them on the same cases, market and model ([evals/RESULTS.md](evals/RESULTS.md)). The single agent has every instruction, tool and source (`evals/agents-single/`).

| Model | Setup | Tries passed | Model calls | Tokens in |
|---|---|---|---|---|
| Qwen, 15 cases, 3 tries | six agents | 43 of 45 | 110 | 228,550 |
| | one agent | 42 of 45 | 90 | 326,166 |
| Gemini Flash-Lite, 23 cases, 3 tries | six agents | 69 of 69 | 162 | 343,825 |
| | one agent | 69 of 69 | 148 | 526,186 |

**Splitting did not make the answers better.** It cut the tokens read by about a third, for some more calls. I keep the split for that and for what code can enforce: outreach cannot place an order, and pilot cannot publish. On these cases, one agent behind the same gate would do.

## Persist and resume

Everything lives in one SQLite file. An event is stored by its id before work starts, so a second delivery is ignored. A model's answer is saved before any of its actions run, so after a crash the same answer is carried on and not asked again. Each outside action has a key that names the business fact (`order-t01-delivery-harness`), is written as `intent`, and becomes `done` after the reply. On restart, open intents are sent again under the same key. The supervisor in `sales_week.py` restarts a dead process.

This gives exactly-once only where the other side honours the key, or where we can see that it already happened. The sandbox and Sim Hours honour it. A plain mail server would not, and a crash between its acceptance and our note could then repeat one message.

## Policy tiers

`act` does it, `act_tell` does it and reports it, `wait` stores it and asks the owner, `never` refuses and tells the agent why. The gate takes the strictest of: kill switch, base rules in code, the owner's rules, the tier in the record. The owner's record can change a tier for that owner. In this market pilot orders and templates wait for the owner; a discount needs a written decision. The gate runs again when an approved action is carried out, so an approval does not outlive an opt-out or a new price.

## What can be added without code

- **A product:** one file in `registries/products/`, naming its delivery channel. `spec-review` was added this way; the eval `second-product` sells and orders it through the same agents.
- **A rule:** one entry in `rules.yaml`. With an `enforce` line it uses one of the existing checks; without one it is text the agents read. A new *kind* of check needs a function in `policy.py`.
- **An agent:** one record with triggers. The runtime wakes it when such an event arrives. A new *tool* needs a function in `tools.py`.
- **An owner:** one file in `registries/owners/`; the Sim Hours adapter builds the same entries from the owner's pages at the start of a run.

## Two markets, one system

`sandbox.py` (the simulated four weeks) and `simhours.py` (the Market Week) offer the same tool names. Everything above them is the same code.
