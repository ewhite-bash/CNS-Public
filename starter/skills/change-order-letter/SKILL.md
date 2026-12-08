---
name: "change-order-letter"
description: "Drafts a change order letter that describes a change in scope, its cost and schedule effect, and the approval needed. Use when the user says: write a change order, the client wants extra work, document this scope change, we need approval for added work."
---

# Change Order Letter

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Project name and original contract or proposal reference
- What changed and who requested it, with date
- Cost impact figure supplied by the user (add, deduct or no change)
- Schedule impact in days, if any
- Who must approve and how

## Steps

1. Read context/business.md if it exists for company details and tone.
2. State the original scope reference in one line.
3. Describe the change factually: what, why, who asked, when.
4. State the cost and schedule effect using only the user's figures; mark gaps [NEEDED].
5. State that work on the change starts only after written approval, if the user's terms say so.
6. Add an approval block with printed name, signature and date lines left blank.

## Output format

- Header with project and reference
- Description of change
- Cost impact
- Schedule impact
- Revised totals only if the user supplied both originals
- Approval block

## Quality checks

- Change is described neutrally with no blame.
- Cost and days match the input.
- Original contract terms are referenced, not rewritten.
- Approval lines are blank.

## Cautions

Not legal advice. Contract terms for changes differ; confirm the notice and approval requirements in the actual contract.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
