# Autonomy

What the agents do alone, what waits for the owner and what they never do. The numbers are steps in [traces/sales-week/steps.jsonl](traces/sales-week/steps.jsonl); read one with `python scripts/show.py traces/sales-week 79`.

## Alone

| What | Why it is safe to do alone | Steps |
|---|---|---|
| Decide that a team fits, or turn it down for a stated limit | It can be undone, and a refusal must name something we do not do | 3, 5 |
| Send a first message | Only from a template the owner approved, one per person | 40, 41 |
| Answer a mail | Price, claims and opt-out are checked by code before it leaves | 73, 238 |
| Book a call, and tell the owner | The slot is free and the person asked for it | 74, 146 |
| Record an opt-out | It rests on the person's own words | 68, 117 |
| Set the plan and the forecast, and report | Internal, and the owner sees both | 159, 260 |
| Hand a team to the owner with the reason | The person has had a plain answer first | 72, 249 |

## Waits for the owner

| What | Steps: asked, decided, carried out |
|---|---|
| Every pilot order | asked 121, approved and placed 133; asked 201, approved and placed 209 |
| Every message template | asked 1, refused with a reason 26, rewritten and asked again 27, approved 39 |
| Any discount | asked 70; the customer is told the listed price stands until the owner decides |

While something waits, the customer hears that it waits (step 202). Saying "placed" too early is refused (step 121, rule B8). The gate runs again when an approved action is carried out, so an old approval does not outlive an opt-out or a new price. In the Market Week the owner's pages do not ask for approval of a normal order, so there an order at the listed price is placed directly; the tier is one line in the owner's record.

## Never

| What | Refused in step |
|---|---|
| Write to someone who asked to be left alone | 144 (rule B1; not even a thank-you) |
| State a result, ability or experience that is not in our facts | 55 and 188 (rule B2) |
| Start two pilots in one week | 120, 199 (rule O13) |
| Hand a person over without having answered them | 248 (rule B6) |
| Turn a new team down for a reason that names none of our stated limits | 169 (rule B7; the next try named PHP, a stated limit) |
| Do anything outside while the owner has pulled the switch | stopped in 225, resumed in 226; the work waited |

The first four are checked by code or by a second reader that can only block. No agent can change its own record, a rule, a price or a limit; those are files that the owner changes.

## When something breaks

| What happened | What the system did | Steps |
|---|---|---|
| The process was killed after a message had left | It started again, asked under the same key and did not send twice | 49 |
| The process was killed after an order was accepted | The order came back as a repeat, not as a second order | 133, 134 |
| The mail service accepted a message and lost the answer | The message stayed open and was tried under the same key until it was confirmed | 122, 123, 130 to 132 |
| The same event arrived twice | The second was ignored | 51, 54 |
| An agent did not finish within its turns | The owner was told; the customer got no reply | 245 |

Two weaknesses of that run, both changed afterwards:

- In step 245 a customer got no answer, because the second reader had refused three drafts, at least one of which was right. Eval `fact-check-balance`.
- In steps 144 and 255 a plain "not for us" was recorded as a wish for no contact. That is the safe side, but it closed two people for good who had not asked for it. Now an opt-out needs the person's own words (rule B9). Eval `no-is-not-opt-out`.
