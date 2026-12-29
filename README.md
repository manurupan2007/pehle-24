# Pehle 24

**The first 24 hours after money leaves your account.**

![Pehle 24 landing page — "Money just left your account? Here's what to do in the next 24 hours."](docs/screenshots/landing-desktop.png)

Pehle 24 turns a panicked phone full of screenshots into an ordered first-24-hours action plan, a ready-to-paste cybercrime complaint, and a live countdown to finish the official complaint on time. Free, no login, mobile-first, English + हिंदी.

Built for **Winter Hacks 2026** (WeMakeDevs × AWS Builder Center, 17–20 December 2026).

> Live demo URL is printed by `deploy/deploy.py` after deployment (Amplify Hosting URL). Architecture details: [`docs/architecture.md`](docs/architecture.md).
https://pehle-24.vercel.app/
## The problem

Someone in the family just sent money after a fake "CBI / digital arrest" video call, a fake courier / refund link, or a fake bank KYC call. The money is gone and the family has screenshots — but no idea what order to do things in.

The first 24 hours matter:

1. **Call the National Cyber Crime Helpline 1930** — get an acknowledgement number by SMS.
2. **Complete the complaint on [cybercrime.gov.in](https://www.cybercrime.gov.in/) within 24 hours** using that acknowledgement number (I4C's stated rule).
3. **Report to the bank** and ask it to stop the transfer; **block the card / reset credentials** if they were shared.
4. **Preserve evidence.** Never pay a "recovery agent" — follow-up only comes through 1930, cybercrime.gov.in or your bank.

Pehle 24 walks a family through exactly that, step by step, with the official sources shown in the app.

## What it does

1. **Add screenshots** (up to 4: payment screen, bank SMS, chat, call log) or fall back to a short manual form.
2. **Bedrock Nova Lite reads them into a structured draft only.** Every field is shown on one confirmation screen — the user corrects anything the model got wrong or missed. The model never decides what to do.
3. **A deterministic Python playbook** builds the ordered 24-hour plan from the confirmed details:
   - `block_card` — *only* when the incident is a card fraud or credentials/card details were shared
   - `call_1930` — milestone: call 1930, note the acknowledgement number (tap-to-dial `tel:1930`)
   - `bank_report` — call the bank's fraud line, get a written complaint reference
   - `portal_complaint` — milestone: complete the complaint on cybercrime.gov.in within 24 hours
   - `preserve_evidence` — screenshots, UTR, chat, call log — keep originals
   - `beware_recovery` — never pay a "recovery" fee; official follow-up only
4. **Live 24-hour countdown** from the time the money left (urgency bands: open → soon → critical → expired), step tick-off with optional 80-character notes, and a private share link so a family member can open the same case.
5. **Reminder workflow.** If the user adds an email, an AWS Step Functions workflow waits for the two milestone steps with task tokens; on timeout it emails a reminder, and loops until done, the deadline, or the reminder cap.
6. **Complaint pack.** A copy-paste-ready complaint narrative, "what to tell 1930", a timeline, and official sources — copy to clipboard, print / save as PDF, or email the pack.
7. **Voice readout.** Short Hindi / English MP3 of the next action via Amazon Polly (Kajal neural).

## Screens

| Landing (English) | Confirm the extracted draft |
|---|---|
| ![](docs/screenshots/landing-desktop.png) | ![](docs/screenshots/confirm-desktop.png) |

| 24-hour plan (English) | Plan in Hindi, mobile |
|---|---|
| ![](docs/screenshots/dashboard-progress-desktop.png) | ![](docs/screenshots/dashboard-hi-mobile.png) |

| Complaint pack | How it works / sources |
|---|---|
| ![](docs/screenshots/pack-desktop.png) | ![](docs/screenshots/how-desktop.png) |

The pre-rendered sample pack PDF is at [`docs/screenshots/pack-sample.pdf`](docs/screenshots/pack-sample.pdf).

## Runs on AWS

| Service | Role |
|---|---|
| **AWS Amplify Hosting** | Mobile-first React/Vite/TS PWA, SPA rewrites, HTTPS |
| **AWS Lambda** (`pehle24-api`, Function URL) | Router, validation, deterministic playbook, pack builder (stdlib + boto3 only) |
| **AWS Lambda** (`pehle24-workflow`) | Step Functions task handlers: register waits, send reminders |
| **Amazon Bedrock — Nova Lite** (`apac.amazon-nova-lite-v1:0`, fallback `us.amazon-nova-lite-v1:0`) | Screenshots → strict JSON draft only |
| **Amazon DynamoDB** (`pehle24-cases`) | Case state, steps, notes, task tokens, reminder counters; TTL 30 days |
| **Amazon S3** (`pehle24-evidence-<acct>-<region>`) | Private screenshot evidence, SSE-S3, public access blocked, TLS-only, 30-day lifecycle |
| **AWS Step Functions** (Standard) | `pehle24-first24h` workflow: waitForTaskToken on `call_1930` → reminder loop → waitForTaskToken on `portal_complaint` → reminder loop → done |
| **Amazon SES v2** | Complaint pack email + reminder emails |
| **Amazon Polly** (Kajal neural, `hi-IN` / `en-IN`) | MP3 voice readout of the next step |
| **Amazon CloudWatch Logs** | 14-day retention; PII-free structured logs (case id, status, timing) |

Full request flow and design decisions: [`docs/architecture.md`](docs/architecture.md).

```
Phone ──► Amplify Hosting (React PWA)
            │ POST /extract  ──► Lambda ──► Bedrock Nova Lite ──► JSON draft ──► user confirms on screen
            │ POST /cases    ──► Lambda ──► DynamoDB + S3 (private) + Step Functions StartExecution
            │ GET  /cases/{id} (X-Case-Token)  ◄── live countdown + plan
            │ POST /cases/{id}/steps/{step}    ──► SendTaskSuccess on the waiting execution
            │ POST /cases/{id}/email-pack      ──► SES
            │ POST /cases/{id}/voice           ──► Polly MP3
            ▼
        Step Functions: WaitAt1930 ─done─► WaitAtPortal ─done─► Done
                            │ timeout            │ timeout
                            ▼                    ▼
                      SES reminder ──► loop or stop (done / deadline / max 5)
```

## Try it locally (no AWS account needed)

Requirements: Python 3.12 (`.venv`), Node 20+ (developed on Node 26), `npm`.

```bash
# terminal 1 — file-backed local API on 127.0.0.1:8787 (routes under /api)
.venv/bin/python server/local_server.py

# terminal 2 — Vite dev server on 127.0.0.1:5173 (proxies /api to :8787)
cd web && npm install && npm run dev
```

Open <http://127.0.0.1:5173>. Local mode writes cases to `.local/db.json`, evidence to `.local/evidence/`, and every email to `.local/outbox/` (also readable at `GET /__dev/outbox`) — nothing leaves the machine.

Optional local flags: `PEHLE_LOCAL_BEDROCK=1` enables real Bedrock extraction (needs AWS credentials), `PEHLE_LOCAL_VOICE=1` enables real Polly voice.

`/health` reports which capabilities are available; the UI degrades gracefully (manual entry when extraction is off, copy-only pack when email is off, hidden voice button when voice is off).

## Deploy to AWS

Everything is one idempotent Python script (boto3 only — no SAM, CDK or AWS CLI needed).

1. **Create an IAM user** with programmatic access and `AdministratorAccess` (or equivalent deployment permissions), and **enable Amazon Nova Lite** in the Bedrock model catalog for your region (`ap-south-1` served through the `apac.` inference profile, or `us-east-1`).
2. **Install credentials locally** — run this yourself; secrets are typed hidden and written only to `~/.aws/credentials` (chmod 600):

   ```bash
   bash scripts/setup-aws.sh
   ```

   It creates `.venv` (boto3, requests, pytest), stores the keys, and verifies STS + Bedrock Nova Lite + SES via `scripts/aws-check.py`.
3. **Deploy:**

   ```bash
   .venv/bin/python deploy/deploy.py --from-email you@example.com
   ```

   This creates or updates, in order: DynamoDB table (`pehle24-cases`), private S3 evidence bucket, SES sender identity, IAM roles, Amplify app + branch (`main`) with SPA rewrite, workflow Lambda, Step Functions state machine, API Lambda, Function URL with CORS locked to the Amplify origin, then builds the web app with `VITE_API_BASE` set to the Function URL and uploads it to Amplify. Re-running is safe: unchanged resources are left alone.
4. **Verify the live stack:**

   ```bash
   .venv/bin/python deploy/smoke.py --email you@verified.example
   ```

   Checks `/health`, the Amplify site (HTML, SPA rewrite, manifest, icon, sample catalogue, API URL baked into the bundle), Bedrock extraction on a synthetic sample, and a full synthetic case lifecycle: create → hidden without token → wrong token 404 → tick steps → email pack (optional) → Polly MP3 (if enabled) → Step Functions RUNNING (optional) → S3 evidence object → delete → evidence and execution gone. Every test case it creates is deleted at the end.
5. **Teardown (when you want to stop costs):**

   ```bash
   .venv/bin/python deploy/teardown.py          # asks you to type 'teardown'
   .venv/bin/python deploy/teardown.py --yes    # no prompt
   .venv/bin/python deploy/teardown.py --yes --delete-ses   # also remove the SES identity
   ```

   Deletes the Amplify app, stops and deletes Step Functions executions/state machine, both Lambdas, log groups, IAM roles and policies, the DynamoDB table and the S3 bucket with its objects. No AWS CLI required.

`deploy.py` options: `--region` (default `ap-south-1`), `--from-email` (or `FROM_EMAIL`), `--frontend-url`, `--skip-web`, `--skip-email`, `--wait-seconds-call` (default 600), `--wait-seconds-portal` (default 3600), `--max-reminders` (default 5), `--retention-days` (default 30).

## Honest limits

- **Not legal or financial advice. Recovery is never guaranteed.** Zero-liability rules have conditions (RBI's 2017 circular requires reporting unauthorised electronic transactions early and does not cover cases where the customer was tricked into authorising the payment; see the sources in the app).
- **AI reads screenshots into a draft form — it is not an OCR guarantee.** The Nova Lite model can misread amounts, dates or UTRs; the confirmation screen exists precisely so the user checks and fixes every field. Nothing the model returns becomes an instruction. If extraction is unavailable, the same form works manually.
- **The complaint pack is a draft to personalise.** Read it, correct it, and file on the official portal. Pehle 24 never files anything on your behalf.
- **No OTPs, PINs, CVVs or full card/account numbers.** The model output is masked before it is shown or stored; the app never asks for secrets and notes are capped at 80 characters.
- **SES sandbox honesty:** a new SES account can only send to verified addresses. Until production access is granted, the complaint pack and reminder emails only reach addresses verified in SES. The UI and emails state this; reminder sending stops after 2 consecutive failed sends.
- **Reminder policy:** for cases with an email, the workflow waits `--wait-seconds-call` (10 min default) for "1930 called" and `--wait-seconds-portal` (60 min default) for "portal complaint done", sending at most `--max-reminders` (5) reminders per milestone, throttled to at most one per ~4 minutes. When the 24-hour deadline passes it sends one final "deadline passed — file the complaint anyway" email and stops. Without an email there is no reminder loop; the page countdown is the reminder.
- **Retention:** DynamoDB cases expire after 30 days (TTL) and S3 evidence objects under `cases/` expire after 30 days (lifecycle rule). Delete a case at any time from the dashboard.
- **Case access is a capability link:** the unguessable `caseId` plus a 32-byte token kept in the URL fragment (`#t=…`, never sent in HTTP access logs); the browser sends it as `X-Case-Token` and stores it in `localStorage`. Anyone with the full link can open the case — share it only with people helping you.
- **Symptom-only product:** no accounts, no bank integrations, no recovery services, no fees.

## Privacy & data

- **What is stored:** the confirmed incident details (type, amount, time, UTR, payee, bank, suspect contacts, channel), step ticks and notes, optional email, up to 4 masked screenshots, the private token hash, and workflow tokens — in your own AWS account.
- **Where:** DynamoDB (`pehle24-cases`, TTL 30d) and a private S3 bucket (SSE-S3, public access blocked, TLS-only, lifecycle 30d). Nothing is shared with the browser local server or any third party beyond Amazon Bedrock (screenshots → draft) and Amazon Polly (readout text → MP3) inside your own AWS account.
- **Logs:** Lambda logs contain case id, action, status and timing only — no amount, UTR, contact, email or screenshot content. Emails are logged masked (`a***@example.com`).
- **Public payloads:** the case JSON never includes the token, token hash or email address — only `emailSet: true/false`.
- **Samples:** every image in `samples/` and `web/public/samples/` is 100 % synthetic (HTML → Chrome), watermarked **SAMPLE · MOCK**, and uses fictional entities only (MockBank, MockPay, `+91 90000 0000x`).

## Tests

- **Backend:** 98 pytest tests — `server/tests/` covering the playbook engine, validation/masking, complaint pack, Bedrock extraction parsing, API router (tokens, status codes, body limits, CORS, rate limit), workflow task handlers and the full case dispatch flow, plus offline checks for the deploy definitions (Step Functions ASL, IAM policies, SPA rewrite rule, deterministic Lambda zip).

  ```bash
  .venv/bin/python -m pytest -q
  ```

- **Frontend:** `npm run typecheck` and `npm run build` (tsc + Vite) pass clean; production build is ~382 kB JS (114 kB gzip) / 69 kB CSS.
- **Browser end-to-end (Playwright, local server + Vite):** landing desktop/mobile, no horizontal overflow, sample prefills, manual validation, confirm + create case, step toggling with notes and auto-advance, reload persistence, share-link token flow, wrong-token 404 without clobbering a saved token, clipboard pack copy, print PDF, Hindi mobile views, delete flow, 404 route, expired/critical countdown states.
- Full test notes and the e2e checklist: [`docs/tests.md`](docs/tests.md).

## Official sources

All of these are linked in the app (they are the only facts Pehle 24 cites):

- **I4C — Cyber Crime FAQ** (helpline 1930; complete the complaint on the portal within 24 hours with the acknowledgement number): <https://i4c.mha.gov.in/FAQ.aspx>
- **I4C — NCRP / CFCFRMS** (complaints flow to banks, wallets and intermediaries): <https://i4c.mha.gov.in/ncrp.aspx>
- **RBI — Notification on customer protection for unauthorised electronic transactions (6 July 2017)** (report early; zero liability within 3 working days for third-party breach, with exceptions): <https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11040&Mode=0>
- **National Cyber Crime Reporting Portal:** <https://www.cybercrime.gov.in/>
- Emergency number **112** is referenced for immediate danger.

More detail per source: [`docs/sources.md`](docs/sources.md).

## Repository layout

```
server/        engine.py (deterministic playbook, pack, voice script, validation, masking)
               extract.py (Bedrock prompt + strict parsing), emails.py (pack + reminder emails)
               app.py (router, validation, storage adapters), aws_services.py (DynamoDB/S3/SES/Bedrock/Polly/Step Functions)
               workflow.py (task handlers), lambda_handlers.py (Lambda entry points), local_server.py (dev server)
               tests/ (pytest, 98 tests)
web/           React 19 + Vite 8 + TypeScript 7 PWA (English + Hindi), styles, dict-en/dict-hi, icons
deploy/        deploy.py (idempotent AWS deploy), smoke.py (live smoke test), teardown.py (remove everything)
samples/       6 synthetic mock incident screenshots + expected.json + generator
scripts/       setup-aws.sh (credential setup) and aws-check.py (STS/Bedrock/SES check)
docs/          architecture, sources, tests, demo script, screenshots, sample pack PDF
```

## Demo video

A 3-minute (2:40 target) walkthrough script — problem, live demo on the deployed AWS stack, honest limits, architecture — is in [`docs/demo-script.md`](docs/demo-script.md).

## AI coding tools disclosure

The code, bilingual copy, prompts and tests were written with an AI coding agent (**OpenCode**, running DeepSeek V4.1 Flash / MiniMax M3.1 Flash chat models) under human direction, review and testing — every feature was verified locally (pytest, typecheck/build, Playwright browser runs) and against the deployed AWS stack with `deploy/smoke.py`. At runtime the product uses **Amazon Bedrock Nova Lite** only to turn screenshots into a draft JSON that the user confirms; the playbook, complaint pack and reminders are deterministic code.

## License

MIT — see [`LICENSE`](LICENSE).
