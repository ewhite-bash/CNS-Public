---
name: "job-site-daily-report"
description: "Converts rough notes from the field into a tidy daily report covering weather, crew, work done, materials, delays, safety and next steps. Use when the user says: write my daily report, clean up today's site notes, daily log, end of day report."
---

# Job Site Daily Report

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Date and project name
- Weather and site conditions
- Crew and subcontractors on site (names or counts as given)
- Work completed and in progress
- Deliveries, materials and equipment
- Delays, issues, visitors, inspections
- Safety notes and next-day plan

## Steps

1. Read context/business.md if it exists for the report header and tone.
2. Sort the notes into the output sections.
3. Keep the user's wording for facts; fix grammar only.
4. Put missing sections as 'Not reported' rather than guessing.
5. List open issues and who owns the follow-up, only if stated.
6. Keep to one page where possible.

## Output format

- Header: project, date, author
- Weather / conditions
- Crew on site
- Work completed
- In progress
- Materials and deliveries
- Delays and issues
- Safety
- Tomorrow's plan

## Quality checks

- No invented headcounts, quantities or times.
- Safety items are never softened or dropped.
- Each issue has a clear statement of what happened.
- Dates are consistent.

## Cautions

Reports can become records in disputes. Record facts only and keep the original notes.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
