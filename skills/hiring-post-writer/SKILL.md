---
name: "hiring-post-writer"
description: "Drafts a job posting or social post to recruit field or office staff, with duties, requirements and how to apply. Use when the user says: write a job ad, we are hiring, help me post a job, recruit a crew member."
---

# Hiring Post Writer

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Job title and location
- Main duties
- Must-have and nice-to-have requirements
- Schedule and employment type
- Pay or benefits the user wants shown
- How to apply and contact

## Steps

1. Read context/business.md if it exists for company description and tone.
2. Write a one-line hook about the role.
3. List duties in short bullets.
4. Separate requirements from nice-to-haves.
5. Show pay or benefits only if the user supplied them; otherwise omit.
6. Add an equal-opportunity line only if the user supplies wording.
7. Offer a short version for social media.

## Output format

- Headline
- About the company (2 sentences)
- Duties
- Requirements
- What we offer
- How to apply
- Short social version

## Quality checks

- No discriminatory or exclusionary wording.
- No invented pay, benefits or claims.
- Requirements are realistic for the role.
- Apply instructions are complete.

## Cautions

Employment advertising and pay-transparency rules differ by place. Not legal advice; check local requirements before posting.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
