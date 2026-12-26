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
```

**One loop, records for the rest.** `opagent/executor.py` runs every agent the same way. An agent is a YAML record: role, tools with a tier each, context recipe, memory rights, triggers, budgets. The four-week sandbox and the Market Week adapter offer the same tool names, so everything above them is the same code.

## Agents

| Agent | Role | Tools beyond `remember` | Hands on to |
|---|---|---|---|
| lead | plans toward the goal, forecasts, reports | propose_template (waits), set_plan, forecast, report_owner, ask | all, through the plan |
| research | decides fit, finds one true observation | delegate, set_stage | outreach |
| outreach | first message and follow-ups | send_message | nobody |
| conversation | answers a person | send_message, book_call, request_discount, record_opt_out, record_inbound, hand_off, forget, schedule_followup, cancel_order, set_stage, delegate | pilot, owner |
| pilot | one order per yes, keeps the customer informed | quote, place_order (waits), send_message, hand_off | delivery channel |
| growth | public posts, where a market has channels | publish_post | nobody |

**How work moves.** Only through the inbox: `delegate` writes an event with a team, a person, a product and one task. A record's `finish_with` says which action ends an event, so a team cannot fall between two agents.

## One agent or several

I built both and ran them on the same cases, market and model ([evals/RESULTS.md](evals/RESULTS.md)). The single agent has every instruction, tool and source.

| Model | Setup | Tries passed | Model calls | Tokens in |
|---|---|---|---|---|
| Qwen, 15 cases, 3 tries | six agents | 43 of 45 | 110 | 228,550 |
| | one agent | 42 of 45 | 90 | 326,166 |
| Gemini Flash-Lite, 23 cases, 3 tries | six agents | 69 of 69 | 162 | 343,825 |
| | one agent | 69 of 69 | 148 | 526,186 |

**Splitting did not make the answers better.** It cut the tokens read by about a third, for some more calls. I keep it for that and for what code can enforce: outreach cannot place an order. On these cases, one agent behind the same gate would do.

## Persist and resume

Everything lives in one SQLite file. An event is stored by its id before work starts, so a second delivery is ignored. A model's answer is saved before its actions run, so after a crash it is carried on, not asked again. Each outside action has a key that names the business fact (`order-t01-delivery-harness`), is written as `intent`, and becomes `done` after the reply. On restart, open intents are sent again under the same key. This gives exactly-once only where the other side honours the key, as the sandbox and Sim Hours do. A plain mail server would not, and a crash at the wrong moment could repeat one message.

## Policy tiers

`act` does it, `act_tell` does it and reports it, `wait` stores it and asks the owner, `never` refuses and tells the agent why. The gate takes the strictest of: kill switch, base rules in code, the owner's rules, the tier in the record. The gate runs again when an approved action is carried out, so an approval does not outlive an opt-out or a new price.

**Added without code.** A **product** is one file in `registries/products/` that names its delivery channel (`spec-review` came in this way; eval `second-product`). A **rule** is one entry in `rules.yaml`; only a new *kind* of check needs a function in `policy.py`. An **agent** is one record with triggers; only a new *tool* needs a function. An **owner** is one file; the Sim Hours adapter builds it from the owner's pages.
