# Pehle 24

**Live:** https://pehle-24.vercel.app/

A free, no-login first-aid guide for the first 24 hours after money leaves your account in a cyber fraud (UPI, bank transfer or card). It turns panic and a phone full of screenshots into one ordered checklist with a live countdown to the 24-hour deadline for completing the complaint on `cybercrime.gov.in`.

Available in **English and Hindi**. Runs as a static React app plus three small Python functions on Vercel — no database, no AWS account.

## What it does

- **Reads screenshots (optional)** with Google Gemini or any OpenAI-compatible vision API. The model only fills a draft form; the user confirms every field.
- **Deterministic playbook** (`server/engine.py`): plain tested Python decides every step, the call script for **1930**, the ready-to-paste complaint text, the printable complaint pack and the official sources (I4C, RBI 2017 circular, cybercrime.gov.in).
- **Works without AI**: manual entry always works. No key is required to use the app.
- **Local-first**: case state (details + step checkmarks/notes) is saved in the browser's `localStorage`. A private link copies the state in the URL fragment (`#s=…`), so it opens on another device without any server storage.
- **Voice**: the browser reads the current step aloud with built-in speech synthesis.
- **Bilingual** EN/HI, installable PWA, printable complaint pack.

## API key (for screenshot reading only)

You have two options:

1. **In-app key bar** — on the Start page, paste a free [Google Gemini API key](https://aistudio.google.com/apikey) (or an OpenAI-compatible key + optional base URL/model). It is stored only in that browser and sent only with `/api/extract` requests.
2. **Server environment variable** (optional) — set `GEMINI_API_KEY` in Vercel project settings (or `OPENAI_API_KEY`, optionally `OPENAI_BASE_URL` / `OPENAI_MODEL`). Then visitors can read screenshots without entering a key.

If neither is present, screenshot reading is simply disabled and the form works manually. Never commit a key to the repo.

## Deploy on Vercel

1. Push this repo to GitHub.
2. In Vercel: **Add New → Project → Import** the repo. No settings to change — `vercel.json` handles everything:
   - builds `web/` (`npm install && npm run build`) and serves `web/dist`
   - exposes `api/health.py`, `api/extract.py`, `api/cases.py` as Python serverless functions
   - SPA rewrite for all non-`/api` routes
3. (Optional) Add `GEMINI_API_KEY` under **Settings → Environment Variables**, then redeploy.

Or from the CLI: `npx vercel --prod`.

## Run locally

```bash
# terminal 1 — API on :8787
.venv/bin/python server/local_server.py

# terminal 2 — web app on :5173 (proxies /api to :8787)
cd web && npm install && npm run dev
```

Set `GEMINI_API_KEY` in the environment (or paste a key in the website's key bar) to test screenshot reading.

Tests and checks:

```bash
cd server && ../.venv/bin/python -m pytest -q
cd web && npm run typecheck && npm run build
```

## Project layout

```
api/                  Vercel Python functions (health, extract, cases)
server/stateless_api.py  Stateless API core: validation, build/toggle case, extract gating
server/engine.py      Deterministic playbook, complaint pack, masking, validation
server/extract.py     Gemini / OpenAI-compatible vision extraction (stdlib urllib)
server/vercel_adapter.py  BaseHTTPRequestHandler adapter for Vercel
server/local_server.py    Local dev server with the same handlers
server/tests/         pytest suite
web/                  React + Vite + TypeScript PWA (bilingual)
samples/              Synthetic SAMPLE · MOCK screenshots + expected facts
docs/sources.md       Official source links
```

## API (all stateless)

- `GET /api/health` → capabilities (whether the server has an AI key)
- `POST /api/extract` → `{ images: [{ mediaType, dataBase64 }] }`; optional headers `X-AI-Provider`, `X-AI-Key`, `X-AI-Model`, `X-AI-Base-Url`; returns validated draft fields
- `POST /api/cases` → `{ action: "create", details }` or `{ action: "build", state }` or `{ action: "toggle", state, stepId, done, note }`; returns the public case view + updated state

## Privacy & limits

- No accounts, no tracking, no database. The plan lives in the visitor's browser or in a share link they copy.
- Screenshots go to the chosen AI provider to draft the form and are not stored by this site. The server never logs amounts, UTRs, phone numbers or complaint text.
- Pehle 24 cannot recover money or guarantee any outcome. It is guidance from official sources, not legal or financial advice. In an emergency call **112**; for cyber financial fraud call **1930**.
- Never enter OTPs, PINs, CVVs, passwords or full card/account numbers — `engine.py` masks secrets automatically, but don't type them.

## License

MIT — see [LICENSE](LICENSE).
