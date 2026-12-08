---
name: "rfp-bid-summary"
description: "Summarizes a solicitation, RFP or bid invitation into key dates, scope, requirements, submission rules and questions to ask. Use when the user says: summarize this RFP, what does this bid require, pull out the deadlines, bid or no bid checklist."
---

# RFP and Bid Summary

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- The full solicitation text or the relevant pages
- Anything the user already knows about the buyer
- The user's capacity and licences, if they want a fit check

## Steps

1. Read context/business.md if it exists for services and service area.
2. Extract dates first: questions due, site visit, submission, award, with time zones as written.
3. List scope, quantities and location exactly as stated.
4. List mandatory requirements and forms, separating must-have from nice-to-have.
5. Note submission method, format and contact.
6. Flag items needing a decision: bonds, insurance, licences, certifications, mandatory meetings.
7. Compare to the user's stated capabilities and mark gaps; do not decide bid or no bid for the user.

## Output format

- Snapshot (buyer, title, location)
- Key dates table
- Scope summary
- Requirements checklist
- Submission rules
- Risks and open questions
- Fit notes

## Quality checks

- Every date and number is quoted from the document.
- Unclear items are listed as questions, not guessed.
- Mandatory items are not buried.
- Page or section reference is given where possible.

## Cautions

A summary can miss details. Read the original document before submitting, and have a qualified person check legal, bonding and insurance requirements.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
