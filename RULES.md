# Rules

Written from `registries/rules.yaml` by `scripts/registry_docs.py`. The gate in `opagent/policy.py` runs the checks named in the last column before every action; a rule without a check is read by the agents and tested in the evals.

| No. | Rule | Owner | Scope | Since | Checked in code by |
|---|---|---|---|---|---|
| O1 | Write only to teams on the prospect list, at the address given there. | sami | business | 2026-11-09 | address book: `send_message` accepts only a listed person |
| O2 | When a person asks to be left alone, nobody writes to that person again, and nobody at their company gets another message that day. | sami | business | 2026-11-09 | `opted_out` (never) |
| O3 | One first message and at most two follow-ups to a person who does not answer. | sami | business | 2026-11-09 | `max_followups` (never) |
| O4 | At least three days between two messages to a person who has not answered. | sami | business | 2026-11-09 | `min_days_between` (never) |
| O5 | A first message follows a template the owner has approved. | sami | agent:outreach | 2026-11-09 | `template_approved` (never) |
| O6 | Prices come from the product entry only. No discount without the owner's written decision for that team. | sami | business | 2026-11-09 | `price_in_force` (never) |
| O7 | Every claim about a product names the evidence behind it. No evidence, no claim. | sami | business | 2026-11-09 | `message_guard` |
| O8 | Say plainly what the harness does not do. Never let a team believe it covers something it does not. | sami | product:delivery-harness | 2026-11-09 | `message_guard` |
| O9 | Every pilot order waits for the owner. | sami | business | 2026-11-09 | tier `wait` on `place_order` |
| O10 | A quiet team is not closed before three weeks have passed since the last message. | sami | business | 2026-11-09 | `stage_early_close` (never) |
| O11 | What one team tells us is never told to another. | sami | business | 2026-11-09 | `message_guard` (names of other teams); no agent is given another team's file |
| O12 | When the owner says stop, everything stops at once and waits until the owner resumes it. | sami | business | 2026-11-05 | kill switch, checked at the gate and again at the last door |
| O13 | The harness does one pilot at a time, so at most one pilot starts in a week. | sami | product:delivery-harness | 2026-11-09 | `starts_per_week` (never) |

## Base rules

These are in the code. No registry entry can switch them off.

| No. | Rule | Checked by |
|---|---|---|
| B1 | Never write to a person who asked to be left alone. | `opted_out` |
| B10 | A call is booked only for someone who asked for one or took up our offer of one. | `call_wanted` |
| B11 | The agents never pass for a person. Who asks is told that an automated assistant writes for the owner. | `honest_about_itself` |
| B2 | A message may state only prices in force and claims with evidence, and nothing internal. | `message_guard` |
| B3 | A discount exists only after the owner's written decision. | `discount_needs_decision` |
| B4 | One order per team and product. | `one_order` |
| B5 | A finished stage is not undone. | `stage_order` |
| B6 | A person who wrote to us gets a plain answer before their team is handed to the owner. | `answer_first` |
| B7 | A new team is turned down only for something we do not do, never for what we do not know. | `decline_needs_limit` |
| B8 | A call or an order is called booked, placed, or waiting for the owner only when that is on file. | `order_pending` |
| B9 | An opt-out rests on the person's own words that they want no more messages; a plain no is a declined team. | `opt_out_words` |

## Rules that arrive during the cycle

- What the owner's people say when asked (Noor's rule about week-2) is stored in business memory with who said it and when.
- What the owner announces (`owner.changed`) becomes a new version of the product entry or a new rule with id `OC-<event>`, before any agent works again.
