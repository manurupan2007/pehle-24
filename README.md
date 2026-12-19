# Pehle 24

**The first 24 hours after money leaves your account.**

Pehle 24 turns panicked post-fraud screenshots into an ordered first-24-hours action plan, a ready-to-paste cybercrime complaint, and a live countdown to complete the official complaint on time.

Built for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center), 17–20 December 2026.

> Work in progress. Architecture: [`docs/architecture.md`](docs/architecture.md).

## Why

When a parent sends money after a fake "CBI / digital arrest" video call or a fake courier / refund link, the family has screenshots and no idea what order to do things in. The first 24 hours matter:

- Call the National Cyber Crime Helpline **1930**.
- Complete the complaint on **cybercrime.gov.in within 24 hours** with the acknowledgement number.
- Report to the bank; block cards or credentials if they were shared.
- Preserve evidence. Never pay a "recovery agent".

Pehle 24 walks a family through exactly that, step by step, with the official sources listed in the app.

## What runs on AWS

| Service | Role |
|---|---|
| Amplify Hosting | Mobile-first React app |
| Lambda (Function URL) | API, validation, playbook, pack, voice |
| Amazon Bedrock (Nova Lite) | Screenshot → structured draft only |
| DynamoDB | Case state, step tracking, task tokens |
| S3 | Private evidence storage (30-day expiry) |
| Step Functions | First-24-hours workflow with human callbacks and reminders |
| SES | Complaint pack and reminder emails |
| Polly | Hindi / English voice readout of the next action |
| CloudWatch | Logs without personal data |

## Safety

- Not legal or financial advice. Recovery is never guaranteed.
- We never ask for OTPs, PINs, CVVs, or full card/account numbers; those are masked.
- All sample screenshots are synthetic and clearly labelled **SAMPLE / MOCK**.
- AI only reads screenshots into a draft form. The user confirms every field. The playbook is deterministic Python.

## License

MIT
