---
name: "meeting-to-action-items"
description: "Turns meeting notes or a transcript into a short summary, decisions, and action items with owners and due dates. Use when the user says: summarize this meeting, pull out action items, who owns what, follow-up notes."
---

# Meeting to Action Items

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Notes or transcript
- Meeting date and attendees
- Any deadlines mentioned

## Steps

1. Read context/business.md if it exists for names and tone.
2. Write a 3-5 sentence summary.
3. List decisions made, separate from discussion.
4. List action items: task, owner, due date. Use [NEEDED] for a missing owner or date.
5. List open questions and parking-lot items.
6. Draft a short follow-up message to attendees.

## Output format

- Summary
- Decisions
- Action items table (task, owner, due)
- Open questions
- Follow-up message draft

## Quality checks

- Every action has an owner or is flagged.
- No due dates invented.
- Decisions match what was said.
- Names are spelled as in the notes.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
