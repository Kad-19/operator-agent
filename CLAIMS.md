# Claims

Each claim names the file that shows it. A number without a file is not claimed.

## About the product (used in messages)

| Claim | File |
|---|---|
| Halden Trail: two graded runs, 94 and 97 of 100 | [evidence/week2/graded-runs.json](evidence/week2/graded-runs.json) |
| Larkspur Pantry: best of four graded runs 97 of 100, over 87 simulated hours | same file |
| It fails: the three runs before that scored 81, 56 and 50 | same file |
| Contract check: 100 in three checks in a row | same file |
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

@@GAPS@@
