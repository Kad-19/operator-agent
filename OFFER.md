# Offer

Written from `registries/products/` by `scripts/registry_docs.py`. Owner: Sami Odeh, Harness for Hire (a simulated business from the interim world).

**Goal:** Eight qualified calls booked in four weeks. A call counts when the person who can decide is in it or is brought into it.

## Delivery harness (`delivery-harness`, version 2, live)

One small written change to your software at a time, built, tested and handed to you as a release you accept or refuse.

**For:** Software teams of 5 to 60 people with a backlog of small, well-described changes, such as a bug to fix, an import to repair or a field to add.

**Price**

- pilot: $900, fixed, for up to three accepted changes
- change: $300, for each accepted change after the pilot

**What we can show**

- `ev-halden`: Halden Trail, a simulated returns desk for an outdoor shop: its two graded runs scored 94 and 97 out of 100. ([evidence/week2/graded-runs.json](evidence/week2/graded-runs.json))
- `ev-larkspur`: Larkspur Pantry, a simulated box-subscription desk over 87 simulated hours: the best of four graded runs scored 97 out of 100. ([evidence/week2/graded-runs.json](evidence/week2/graded-runs.json))
- `ev-failed-runs`: It does fail: on Larkspur Pantry the three earlier graded runs scored 81, 56 and 50 out of 100 before the 97, all on the same day. ([evidence/week2/graded-runs.json](evidence/week2/graded-runs.json))
- `ev-contract`: It takes work through one documented front door (submit an order, ask for its status) and scored 100 in three contract checks in a row on the simulation platform. ([evidence/week2/graded-runs.json](evidence/week2/graded-runs.json))
- `ev-once`: In the best Larkspur Pantry run 312 of 312 simulated cases were handled exactly once, and both checks on a change ordered mid-run passed. ([evidence/week2/axes.json](evidence/week2/axes.json))

**What it does not do**

- work on mobile apps (iOS, Android)
- installation on the customer's own servers or without internet
- security certificates or health-data agreements (SOC 2, ISO 27001, HIPAA)
- stacks we have no measured result for; we say so for Go, Java, C#, C++, Ruby, PHP and firmware
- round-the-clock support or a phone line

**Capacity:** one pilot at a time; a pilot takes about a week. **Delivered through:** `factory-v1`

**Answers to common questions**

- *Who reviews the code?* You do. Nothing counts as delivered until your team accepts the change, and you pay only for accepted changes. (owner's terms)
- *How do you avoid doing things twice?* Each order carries one key. Asking again with the same key is recognised as the same order, so a retry does not repeat it. In our best simulated run 312 of 312 cases were handled exactly once. (ev-once)
- *Who sees our code?* We have no certificate to show. The pilot needs only the files for the change you choose, and you decide which ones to share. (owner's terms)

## Spec review (`spec-review`, version 1, live)

A written review of one short spec - what is unclear, what is missing, what to test - returned the next working day.

**For:** Teams that have work to hand over but no written spec, or one they do not trust.

**Price**

- pilot: $120, fixed, for one spec of up to two pages

**What we can show**

- `ev-sample-review`: A sample review of a one-page spec, listing nine open questions and five tests, can be sent on request. ([evidence/spec-review/sample-review.md](evidence/spec-review/sample-review.md))

**What it does not do**

- writing the software

**Capacity:** three a week. **Delivered through:** `review-form`
