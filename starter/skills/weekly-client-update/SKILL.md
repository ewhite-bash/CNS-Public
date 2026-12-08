---
name: "weekly-client-update"
description: "Writes a concise weekly status update for a client covering progress, upcoming work, issues and decisions needed. Use when the user says: write the weekly update, client status report, project update email, progress summary."
---

# Weekly Client Update

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Project and client names
- Work done this week
- Planned work next week
- Issues, risks or delays
- Decisions or approvals needed from the client
- Budget or schedule status the user wants to share

## Steps

1. Read context/business.md if it exists for tone and signature.
2. Lead with the overall status in one sentence.
3. List completed work in plain language.
4. List next week's plan, marked as planned, not promised.
5. List issues with what is being done about each.
6. List decisions needed from the client with a requested-by date only if supplied.
7. Keep it to what fits on one screen.

## Output format

- Status line
- Done this week
- Next week
- Issues and risks
- Needed from you
- Signature

## Quality checks

- Plain language, no jargon.
- Bad news is stated early and clearly.
- No invented percentages or dates.
- Every ask has a clear owner.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
