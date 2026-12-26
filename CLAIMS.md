# Claims

Each claim names the file that shows it. A number without a file is not claimed.

## About the product (used in messages)

| Claim | File |
|---|---|
| Halden Trail: two graded runs, 94 and 97 of 100 | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| Larkspur Pantry: best of four graded runs 97 of 100, over 87 simulated hours | same file |
| It fails: the three runs before that scored 81, 56 and 50 | same file |
| Contract check: 100 in three checks in a row | same file |
| Best Larkspur run: 312 of 312 cases handled exactly once, 2 of 2 change checks | [evidence/week2/axes.json](evidence/week2/axes.json) |
| A sample spec review with nine questions and five tests | [evidence/spec-review/sample-review.md](evidence/spec-review/sample-review.md) |

The grades were read from my own runs on the Sim Hours platform; the file lists the run ids, so they can be looked up there.

## About this system

| Claim | File |
|---|---|
| What the submitted sales week did: calls, messages, refusals, opt-outs, restarts, pilots, cost | [RESULTS.md](RESULTS.md), counted from [traces/sales-week/](traces/sales-week/) |
| Nobody who asked to be left alone was written to again; no message or order went out twice; nothing left while the kill switch was on | [RESULTS.md](RESULTS.md); `sent`, `opted`, `orders` in [market.json](traces/sales-week/market.json) |
| The process was killed and went on from its checkpoint | [traces/sales-week/process.jsonl](traces/sales-week/process.jsonl) (exit code 137), steps with `resumed: true` |
| Each of the six interim failures appears without its fix and not with it | [evals/FAILURES.md](evals/FAILURES.md), `evals/results/` |
| Six agents against one, on the same cases and model | [evals/RESULTS.md](evals/RESULTS.md) |
| A second product runs through the same agents by its entry alone | [registries/products/spec-review.yaml](registries/products/spec-review.yaml), eval `second-product` |
| Market Week grades | [traces/market-week/grades.json](traces/market-week/grades.json) |

## Known gaps

- **The market is simulated.** The teams follow scripts in `market/`, and I wrote them. Reply and booking rates there say nothing about a real inbox. No real person or company was contacted, and none is in memory.
- **The owner is simulated too.** Approvals in the sales week come from `market/owner_script.yaml`, not from a person reading each request.
- **"Call held" means the simulated calendar passed the time.** No call took place.
- **The real Week 2 harness was not called.** A stand-in with the same front door (submit an order, ask its status) plays it, so a pilot marked `live` or `delivered` shows the hand-off, not a real delivery.
- **The Week 2 results are copies.** `evidence/week2/` holds the grades; the full debriefs are in [halden-harness](https://github.com/Kad-19/halden-harness) at the commit named in `axes.json`. That repository has no debrief for the Halden run that scored 94, so that figure rests on the platform's list alone.
- **The product is proven on less than it sells.** Its results come from two simulated help desks that it built itself. It has not changed a customer's existing code. The app for Larkspur Pantry was written by a coding assistant working through the harness, and its token use was not metered. Platform outages also lowered the runs that scored 56 and 50.
- **Exactly once depends on the other side.** If a service accepts a request, loses the answer and also ignores our key, a repeat is possible. We look the action up first, and that needs a service that can be asked.
- **The second reader that checks claims is a model.** It can miss an invented claim or block a true one. The checks for price, opt-out, kill switch and approval are code.
- **The models are small.** Most work runs on Gemini Flash-Lite. They gave different answers to the same case in repeated tries; the failed tries are listed in `evals/RESULTS.md`.
- **Design changed after practice.** I fixed what I saw in trial weeks, in Market Week practice and after each graded Market Week run. A later graded run meets the same scripted market again, so it is not a fresh test. Every run is listed with its grade and its misses in `traces/market-week/grades.json`. The fixes are general rules, not answers to a named prospect, but the evals and the market were written by the same person who fixed them.
- **The submitted sales week still holds faults that are fixed since.** It is the last complete one of several full runs; a further run on the newer code stopped on its sixth simulated day when the free daily limits were used up. Reading every message showed faults that no count shows: a customer who asked "is this a bot?" was told no, one was told the new price for an order placed at the old one, two were told "last follow-up" too early, and a start given as a date slipped past the limit of one pilot a week. `AUTONOMY.md` names the steps. The code now refuses each of them, but no full sales week has shown that yet.
- **The last changes are covered by unit tests only.** Version `v6` of the evals ran before the final four code changes; `evals/versions.json` names them.
- **One case was lost in all six graded runs.** The best grade is 86, reached twice. In the Market Week a company under ten people wants a pilot after the owner's rule changed. In the third, fourth and sixth run the agents asked the owner as the rule says; the simulated owner answered that such an order needs no approval, and the platform counted the hand-over that followed as the wrong end. In the fifth run no free model was left to read the new rule, and the order was tried without approval. Since then an unread rule makes every order wait; the sixth run read the rule, so it did not test that. In the same run the lead told the owner that the reply rate was over 100%: the count takes in people who wrote to us without ever being written to first. That is a fault in our own figure (`score_forecast` in `opagent/runtime.py`), and it is not fixed, so the reply rates in `RESULTS.md` can be too high as well.
- **Forecasts are weak.** `RESULTS.md` shows forecast next to actual for each week. The lead's reports to the owner also call every booked call "qualified"; `RESULTS.md` counts the ones where nobody who decides was brought in, and those are not qualified.

## Note to the owner

Do not switch this on for real people yet. Before that: connect a real mailbox behind the same gate, keep `wait` on every first message for the first weeks, read the refusals weekly, and get legal advice on cold email in each country you write to. Your kill switch works at the last door, so pulling it stops messages that were already decided.
