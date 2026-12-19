# Pehle 24 — architecture

**One line:** React PWA on Amplify Hosting → Lambda Function URL → Bedrock Nova Lite (screenshots → JSON draft) + deterministic Python playbook → DynamoDB / S3 → Step Functions wait states + reminders via SES + Polly voice.

## Components

| Layer | Service | What it does |
|---|---|---|
| Web app | **AWS Amplify Hosting** | Static React/Vite build, mobile-first, served over HTTPS |
| API | **AWS Lambda** (Function URL, `AuthType: NONE`) + `pehle24-api` | `/extract`, `/cases`, `/cases/{id}`, `/cases/{id}/steps/{step}`, `/cases/{id}/email-pack`, `/cases/{id}/voice`, `DELETE /cases/{id}`, `/health` |
| Workflow | **AWS Lambda** (`pehle24-workflow`) + **AWS Step Functions** Standard | First-24-hours state machine: wait for "1930 called" with task token → reminder loop on timeout → wait for "portal complaint done" with task token → reminder loop → done |
| AI | **Amazon Bedrock — Nova Lite** (`apac.amazon-nova-lite-v1:0`, fallback `us.amazon-nova-lite-v1:0`) | Reads up to 4 screenshots, returns strict JSON draft only; model never decides actions |
| State | **Amazon DynamoDB** (`pehle24-cases`, on-demand, PK `caseId`, TTL 30d) | Confirmed incident, steps, notes, task tokens, reminder counters, email |
| Evidence | **Amazon S3** (`pehle24-evidence-<acct>-<region>`) | Private screenshot evidence, SSE-S3, public access blocked, 30-day lifecycle |
| Email | **Amazon SES** (v2) | Complaint pack + reminder emails |
| Voice | **Amazon Polly** (Kajal neural, `hi-IN` / `en-IN`) | Short MP3 readout of the current step in Hindi/English |
| Logs | **Amazon CloudWatch Logs** | Structured logs without PII (case id + status + timing only) |

## Request flow

```
Phone ──► Amplify (React)
            │ 1. POST /extract  { images: [dataUrl...] }
            ▼
        Lambda api ──► Bedrock nova-lite (converse)  ──► JSON draft
            │          parse + validate + mask (OTP/PIN/card/account) → fields + flags
            │ 2. user confirms fields on screen
            │ 3. POST /cases { details, images, email }
            ▼
        validate → DynamoDB put → S3 put evidence → Step Functions StartExecution
            │ 4. GET /cases/{id}  (header X-Case-Token)
            ▼
        playbook(details) + status + serverNow ──► dashboard with 24h countdown
            │ 5. POST /cases/{id}/steps/call_1930 { done, note }
            ▼
        DynamoDB update → SendTaskSuccess(current task token)
            ▼
        Step Functions: WaitAt1930 ──done──► WaitAtPortal ──done──► Done
                            │ timeout                  │ timeout
                            ▼                          ▼
                      SendReminder (SES) ──► loop or stop (deadline/max attempts)
```

## Key decisions

- **Function URL instead of API Gateway**: fewer moving parts, HTTPS out of the box, CORS config managed by Lambda. Still genuine AWS cloud.
- **Single API Lambda with in-code routing**: no framework dependency, fast cold start, Lambda zip is pure stdlib + boto3 (present in runtime).
- **Step Functions task-token wait states**: the "hard part" — waiting for a human callback across hours while routing reminders, instead of a cron hack. The API resumes the execution with `SendTaskSuccess`. Race-safe: `register_wait` immediately completes if the step was already ticked.
- **Case capability URL**: `caseId` (unguessable, ~60 bits) + `token` (32 random bytes in URL fragment, never sent in access logs). API requires `X-Case-Token`. No accounts, no personal data beyond an optional email.
- **Bedrock boundary**: the model sees screenshots and returns JSON with nullable fields. A validator turns anything unexpected into `null` ("Not found — please check"). Nothing the model returns becomes an action.
- **Deployment**: one idempotent Python script (`deploy/deploy.py` via boto3) creates/updates all resources and prints URLs. No SAM/CDK bootstrap dependency. `deploy/smoke.py` verifies the live stack end to end.
- **Local development**: `server/local_server.py` reuses the same router with file-backed local services so UI and playbook can be developed without AWS.

## Repository layout

```
server/        engine.py (pure playbook, narrative, validation, masking)
               extract.py (Bedrock prompt + parsing)
               app.py (Lambda handler + router + storage adapters)
               workflow.py (Step Functions task handlers)
               local_server.py (dev server)
               tests/ (pytest)
web/           React + Vite + TypeScript app
deploy/        deploy.py (idempotent AWS deploy), smoke.py (live smoke test), teardown.py (remove all resources)
samples/       synthetic mock incident screenshots (generated, clearly labelled)
scripts/       setup-aws.sh (writes ~/.aws/credentials from hidden prompts)
docs/          architecture, sources, tests, demo script
```
