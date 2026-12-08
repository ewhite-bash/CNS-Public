---
name: "invoice-follow-up"
description: "Drafts payment reminder messages at the right level of firmness for an unpaid invoice. Use when the user says: chase this invoice, write a payment reminder, past due follow-up, collections email."
---

# Invoice Follow-Up

## What you need from the user

Ask for anything missing from this list. Never invent numbers, prices, dates, names, quantities or legal terms; use [NEEDED] for gaps.

- Customer name and contact
- Invoice number, amount and due date as shown on the invoice
- Days past due and earlier reminders sent
- Payment methods and terms the business uses
- Desired tone: friendly, firm or final

## Steps

1. Read context/business.md if it exists for payment terms and signature.
2. Pick the stage: first nudge, second reminder, firm notice.
3. Quote the invoice number, amount and due date exactly as supplied.
4. Provide payment instructions from the user only.
5. Offer a clear next step and reply-by date if the user gave one.
6. Do not state late fees, interest or legal action unless the user supplied them.

## Output format

- Subject line
- Message body
- Optional text-message version
- Suggested next step if no reply

## Quality checks

- Figures match the invoice.
- Tone fits the stage.
- No threats or invented fees.
- Short enough to read quickly.

## Cautions

Collection rules and late-fee limits vary by place. This is not legal or financial advice; check local rules before escalating.

## Approval

Show the result to the user as a draft first. Anything that will be sent, posted, signed, paid or filed is not final until the user approves it.

## Reference files

- references/example-input.md - a made-up sample input
- references/checklist.md - review checklist
