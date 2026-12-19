# Pehle 24 — tests

Last run: 19 December 2026 on the build machine (local mode, no AWS credentials needed).

## Backend — pytest

```bash
.venv/bin/python -m pytest -q
# 98 passed
```

| File | Covers |
|---|---|
| `server/tests/test_engine.py` | time parsing (IST / UTC), urgency bands (open / soon / critical / expired), deadline math, step order with and without `block_card`, input validation, masking of OTP/PIN/CVV/card/account patterns, complaint pack + narrative + voice script, Hindi/English strings |
| `server/tests/test_extract.py` | Bedrock prompt shape, strict JSON parsing of model replies, nullable-field sanitising, fallback when the model is unavailable, mask flags |
| `server/tests/test_app.py` | every route and status code (`/health`, `/extract`, `/cases`, `GET/POST/DELETE`, `email-pack`, `voice`, `OPTIONS`), body-size limit 413, token auth (404 for missing case and wrong token), step validation, rate limit 429, email masking, delete cleanup |
| `server/tests/test_workflow.py` | `register_wait` (stores token, race-safe immediate `SendTaskSuccess` when already ticked, bad events), `send_reminder` (wait loop, throttling, max attempts, past-deadline final notice, 2 consecutive failed sends → stop, missing email, deleted case), full dispatch flow across the fake services in `server/tests/fakes.py`, and the handler's clean-stop fallback if a reminder throws |
| `server/tests/test_deploy.py` | offline checks for `deploy/deploy.py`: deterministic Lambda zip contents, Step Functions ASL structure (waitForTaskToken states, `ResultPath: null`, timeouts, choice states without top-level `Next`, reminder `ResultSelector`), required IAM actions per role, SPA rewrite rule shape |

The tests use in-memory fakes (`server/tests/fakes.py`) for DynamoDB / S3 / SES / Step Functions / Bedrock / Polly so the exact router and workflow code that runs in Lambda is tested without AWS.

## Frontend — typecheck + production build

```bash
cd web
npm run typecheck     # tsc --noEmit -p tsconfig.json — clean
npm run build         # copy-samples -> tsc -> vite build — clean (~1 s)
```

Production bundle: ~382 kB JS (114 kB gzip), ~69 kB CSS (includes self-hosted Fraunces, Inter, Noto Devanagari variable fonts). PWA manifest and icons (`web/public/icons/icon-192.png`, `icon-512.png`, `favicon.svg`) are tracked in git.

## Browser end-to-end — Playwright (local mode)

Ran against `server/local_server.py` (127.0.0.1:8787) + `npm run dev` (127.0.0.1:5173) with system Chrome (`/usr/bin/google-chrome-stable`). Scripts live in `/tmp/opencode/e2e_*.py` on the build machine; they are throwaway harnesses, not part of the repo.

### Landing
- Desktop (1440×950) and mobile (390×844): no horizontal overflow (`scrollWidth === clientWidth`), hero stamp visible, sections render, no console errors.
- Hindi (`p24.lang=hi`) desktop + mobile: all 293 dictionary keys resolve in both languages (key parity checked), Devanagari typography loads.
- `/how` renders the flow, AI → code boundary, AWS stack list, data points, official sources, honest limits.
- Unknown route `/nope` shows the 404 page.

### Sample prefill + confirmation
- `?sample=digital-arrest` prefills ₹49,000, 15:10, `cbi.verify@okmock`, shows the "sample incident" fallback notice, confirms → creates `p24-…` case and navigates to `/case/{id}`.
- `refund-scam` → ₹12,499, 11:25, `credential_compromised: true`, 2 suspects.
- `card-otp` → ₹8,750, 09:05, card compromised → 6 steps including `block_card` first.

### Manual validation
- Empty submit shows per-field errors; amount outside ₹1–₹1,00,00,000 shows "Enter an amount between ₹1 and ₹1,000 crore."; bad email rejected; incident-type validation; all inline, no page reload.

### Case dashboard
- Live countdown from `serverNow` + stored deadline; urgency bands verified with critical (20 h left) and expired cases; expired banner "24-HOUR WINDOW PASSED" with "file anyway" guidance.
- Step toggle: ticking `call_1930` with a note marks it done, saves, advances next/open step, counts progress; unticking restores.
- Reload persistence: ticked steps, notes and open card survive reload.
- Delete: modal → confirm → token cleared from `localStorage` → API delete → `/case/{id}` shows "We couldn't open this case"; S3/local evidence object removed (verified in backend tests and live smoke test).
- All-done state ("ALL STEPS DONE / You did the hard part").

### Share links and tokens
- Visiting `/case/{id}#t={token}` saves the token, strips the fragment, and loads the case.
- Opening a wrong token shows "We couldn't open this case" and does **not** overwrite a previously saved good token.
- Reload with saved token works. `localStorage` keys are `p24.tok.<caseId>`; a bad link never saves one.

### Complaint pack
- Pack facts (amount, UTR, payee, bank, suspects, incident type), timeline entries including the 24-hour deadline (`formatIstDate`), copy-to-clipboard narrative, print stylesheet → `pack-desktop.pdf` saved (A4, background on).
- Email pack button: sends in local mode, shows masked `sentTo` (from `.local/outbox`), 429 on rapid second click.

### Hindi + mobile
- Case dashboard and pack in Hindi at 390×844: Devanagari text renders, no overflow, voice button language defaults to Hindi.
- Pack Hindi mobile full-page rendered and packed into `docs/screenshots/pack-hi-mobile.png`.

### Production build preview (built bundle + service worker)

Built with `VITE_API_BASE=http://127.0.0.1:8787/api`, served with `vite preview` on 127.0.0.1:4173 (with SPA fallback), mobile 390×844:

- Landing renders, no overflow, title correct; service worker installs and activates.
- `dist/sw.js` syntax checked with `node --check`; install precaches the 62 shell entries (`/` + hashed assets + icons + manifest, excluding `/samples/*`); cache name includes a content hash so a redeploy replaces the old cache.
- `/start?sample=digital-arrest` prefills from the built bundle, create case → dashboard loads against the local API with CORS, tick `call_1930` + note → reload keeps state, `/case/{id}/pack` shows the pack with UTR, `/how` renders, unknown route shows the 404 page.
- With the browser context set offline: navigating to `/` still boots the app shell from the service worker cache and renders the landing headline (only the expected `ERR_INTERNET_DISCONNECTED` logs from the `/health` fetch and the offline 503 probe appear while offline).

### Console
- Zero page errors across all online runs. The only console errors observed online were the expected 404 network logs from deliberate wrong-token tests.

## Live AWS smoke test — `deploy/smoke.py`

Not yet run against a live stack in this repo's history (deployment is the final step and awaits AWS credentials). The script checks:

1. `GET /health` → `ok: true`, `service: "pehle24"`, capabilities (`extract`, `email`, `workflow` expected true; `voice` reported).
2. Amplify site: landing HTML contains "Pehle 24", SPA rewrite `/case/p24-doesnotexist` returns the app shell (200), manifest `short_name: "Pehle 24"`, `/icons/icon-192.png`, `/samples/expected.json`, and the built JS bundle contains the deployed API hostname (`VITE_API_BASE`).
3. `POST /extract` with two synthetic sample images → `ok: true` + parsed fields (`amount`, `incident_type`, `channel`, `utr`, `payee`, `occurred_at`).
4. Full synthetic case: `POST /cases` (with `isSample: true`, one screenshot) → case id + private token; playbook order; 24 h countdown live; `evidenceCount: 1`; `workflowActive` true when email given.
5. Token checks: no token → 404, wrong token → 404, correct token → 200 and payload contains no token.
6. Unknown step → 404, malformed toggle → 400, tick `call_1930` with note → done + next `bank_report`; tick `bank_report` → next `portal_complaint`.
7. Email pack (with `--email`): 200 `ok: true` + masked `sentTo`, second call within 10 s → 429.
8. Voice (if `voice` capability): Hindi MP3 bytes >1000, `contentType: "audio/mpeg"`, non-empty script.
9. Workflow (with `--email`): a RUNNING execution for this case exists; S3 object `cases/{id}/evidence/1.png` exists.
10. Delete: 200, case → 404, S3 object gone, execution no longer RUNNING.

Pass `--api` / `--web` to bypass boto3 discovery; `--skip-extract` to skip Bedrock; `--keep` to leave the test case in place.

## Known gaps / not yet verified

- Live AWS paths (real SES delivery, real Step Functions timeout → reminder email, real Polly synthesis, real Bedrock extraction quality on the six synthetic samples) are implemented and unit-tested with fakes, but only `deploy/smoke.py` exercises them on the deployed stack — run it after `deploy/deploy.py` and record results in the submission notes.
- Real-user timed tests (3–5 people) are planned after the live URL exists.
- No automated accessibility audit beyond semantic checks (labels, roles, aria-live, focus handling in the delete modal); a manual keyboard/screen-reader pass is recommended before submission.
