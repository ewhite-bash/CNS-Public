---
name: "ai-process-audit"
description: "Audits one business process for AI and writes a short report: hours and dollars that could come back, where AI can help, the first workflow to start with, where a person checks the work, and a data-risk check. Use when the user says: audit this process, where could AI help my business, what should I automate first, how much time could AI save us, AI readiness check."
---

# AI Process Audit

Free audit from CloudNSite. It uses only what the user tells you in this chat. Nothing is stored or sent anywhere.

## Rules

- Ask one question at a time. Show the options in plain words and let the user pick one or more where the question allows.
- Never invent numbers, names, prices or results. If the user skips a question, say so in the report.
- The hours and dollars are planning estimates, never a promise. Say so.
- If the `ai-process-audit` MCP tools are available, use them: `get_audit_questions` for the next questions, `get_audit_report` for the final report. Otherwise follow the steps below.

## Steps

1. Ask: what is slowing the business down? Growth (answering and following up with customers), Operations (slow, manual, error-prone work behind the scenes), or Both.
2. Ask: which best describes the business (healthcare, legal or professional services, real estate, hospitality, e-commerce, finance or accounting, field services, general or other)? Team size (1 to 10, 11 to 50, 51 to 249, 250 or more)? Their role? Main systems (spreadsheets and email, a CRM or industry software that mostly works, several tools that do not talk to each other, a custom or older system)?
3. If Growth or Both: where does growth stall (leads scattered, slow follow-up, unanswered contacts, slow quotes, silence after the first job)? How are inquiries handled (high volume and repetitive, moderate, low and complex, minimal)? Roughly how many new inquiries a month (dozens, hundreds, thousands, tens of thousands)?
4. If Operations or Both: which workflows to fix (intake or onboarding, scheduling, document processing, customer support, billing or invoicing, dispatch, reporting or data entry, other; the first one picked is where to start)? Hours a week the team spends on that and other repeat manual work (under 5, 5 to 10, 10 to 20, 20 or more)? Rough cost of one hour (under $25 an hour, $25 to $50 an hour, $50 to $100 an hour, over $100 an hour)? Monthly volume through that workflow?
5. What starts the work (a call or message, a web form or email, a schedule, a file arriving, a person handing it off)? Where should a person check the work (every item, exceptions only, the final output, not sure)?
6. If healthcare, legal or finance: ask whether AI would touch patient information, privileged client matters, or regulated financial records.

## Output format

# AI Process Audit
- **Hours and dollars (an estimate):** a range of hours a week, the midpoint, and dollars a year as midpoint x 52 x the hourly cost. If cost was not answered, assume $40 an hour and say so. On the Growth-only path the cost question is not asked, so the dollars always use the $40 an hour assumption: say that plainly.

## How the hours are worked out (use this when the tools are not available; never other numbers)

- **Operations:** start from the repeat-work answer: under 5 = 2 to 5, 5 to 10 = 5 to 10, 10 to 20 = 10 to 20, 20 or more = 20 to 30 hours a week. With n workflows picked, low = round(start low x min(0.6, 0.15 x n)), high = round(start high x min(0.75, 0.25 x n)); never below 1.
- **Growth:** points = inquiries (high volume repetitive 2, moderate 1, otherwise 0; if several are picked, the highest) + monthly volume (dozens 0, hundreds 1, thousands 2, tens of thousands 3) + (number of stalls picked minus 1, at most 3). Hours a week by points 0 to 8: 1-2, 2-3, 2-4, 3-5, 4-6, 5-8, 6-9, 7-10, 8-12. If inquiries is only "minimal", growth adds 0.
- **Both:** add the Operations and Growth ranges.
- **Hourly cost:** under $25 an hour = 20, $25 to $50 an hour = 37, $50 to $100 an hour = 75, over $100 an hour = 125 (use the highest picked).
- **Three places AI can help:** from the workflows or stalls picked, each as a draft step a person approves.
- **Your first workflow:** the first workflow picked.
- **Where a person checks the work:** from their answer.
- **Data check:** plain statement for regulated data; settle it before building.
- **Your foundations:** whether their systems share data.
- **Next step:** the free AI Readiness Mini Assessment at https://cloudnsite.com/mini-assessment gives a matched next step.

## Quality checks

- Every number traces to an answer the user gave or the stated $40 an hour assumption.
- No promise of savings. No claim about specific tools the user did not name.
- The report is under one page.
