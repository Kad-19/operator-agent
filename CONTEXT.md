# Context

An agent gets only what its record lists. `opagent/context.py` builds the prompt from named sources, in order, each cut to its own size; `pinned` sections (the event and our promises) are never cut. If the whole is still over budget, the last unpinned section is dropped. Every step in `traces/` stores the full text the agent saw, with the size of each section and what was cut.

## Per agent

Sizes are tokens, estimated as characters / 4. The records are in `registries/agents/`.

| Agent | Woken by | Reads, in this order | Budget | Writes | Kept out on purpose |
|---|---|---|---|---|---|
| lead | start, weekly check, owner's change | event, goal, pipeline counts, plan, forecast scores, rules, business memory, owner's people, templates, offer | 3,500 | plan, forecast, report, templates, business and work memory | message texts and any single prospect's file |
| research | a new team | event, that team, offer | 2,500 | prospect memory (fit, observation) | other teams, message history, plan |
| outreach | a task from research, a due follow-up | event, promises, goal, team, prospect memory, thread, templates, owner's style, plan, offer, evidence | 4,000 | nothing but the message | other teams, pipeline totals, costs |
| conversation | an incoming mail, a call that was held | event, promises, team, prospect memory, thread, goal, offer, evidence, objections, rules, business memory, owner's style, free slots, matching skill | 6,000 | prospect memory, follow-ups | other teams, pipeline totals, costs |
| pilot | a yes, a delivery update | event, promises, team, prospect memory, thread, goal, offer, rules, business memory | 4,500 | prospect and work memory | other teams, pipeline totals, costs |
| growth | a campaign that is due | event, channels and results so far, offer, evidence | 3,000 | the post | every prospect's file and message |

A **skill** is a short text in `registries/skills/` that is added only when its pattern matches the event, such as the page on price questions.

## Where each shared fact lives

One place each. Agents get it from there at every step; no prompt carries a copy.

| Fact | Home | Who changes it |
|---|---|---|
| Price, offer, limits, evidence | product entry | the owner; a change is a new version |
| Rules | rule entries | the owner |
| Who asked to be left alone | prospect memory, `do_not_contact` | code, before any model reads the mail |
| Plan and forecast | business memory | lead |
| Team stage | pipeline table, mirrored in the store | the tool that makes the change |
| What was sent, ordered, booked | action ledger | the executor |
| Public facts on a team | the team's board, read again at each step | nobody; a copy is kept only with its time |

A price is never handed over as a number. The agent writes `{{price:delivery-harness}}`, and the sender fills in the price in force at that second. That is why a change on day 14 cannot be missed by an older draft.

## Memory

Three scopes, one table: **prospect** (one person or team), **work** (state of a piece of work), **business** (rules learned, plan, owner's edits). Every row has its source event, its time and the agent that wrote it.

- **Replacing:** a new value under the same key marks the old row `replaced_by` with the time. The old one stays readable for an audit but never enters a prompt.
- **Forgetting:** `forget` empties the rows of one person. The wish not to be contacted is the one thing kept, because deleting it would let us write to them again.
- **Learning from the owner:** when the owner edits or refuses something, the change is stored as `edit:` in business memory and is shown to outreach and conversation as the owner's style.
- `memory/week-1` to `week-4` hold the three scopes as they stood at the end of each simulated week of the submitted run.

## Compaction and promises

The last four messages of a thread are shown in full, older ones as one line each. Promises do not depend on that: when we promise something, or a call or an order is made, it is stored with `commitment: true` and shown in the pinned `commitments` section for as long as it stands. The eval `ignored-opt-out` shows the cost of relying on the thread: a wish at the end of a long mail was cut off, and the follow-up went out.
