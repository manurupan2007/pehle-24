# Pehle 24 — 3-minute demo video script

**Target runtime:** 2:35–2:45 (hard limit under 3:00). Record at 1440×900 or 1280×720 on the deployed Amplify URL, browser zoom 110–125 %, with a phone-sized window for one beat. Use the synthetic sample incident (never a real screenshot). Voiceover: English (add Hindi subtitles/captions where natural). Everything shown is live on AWS.

## Beat sheet

| # | Time | On screen | Voiceover / action |
|---|---|---|---|
| 1 | 0:00–0:15 | **Black → title card**: "Money just left your account. You have 24 hours." then the Pehle 24 landing page. | "When a parent sends money after a fake CBI video call or a fake refund link, the family panics. They have screenshots — and no idea what to do first. This is Pehle 24." |
| 2 | 0:15–0:30 | Landing page scroll: hero, "From panic to a plan in three steps", safety strip with official sources. Click **EN / हिं** toggle to show Hindi. | "It turns screenshots into an ordered first-24-hours plan — in English and Hindi. Free, no login, mobile-first." |
| 3 | 0:30–1:00 | Click **Try a sample incident** → Start page fills with the digital-arrest sample (₹49,000, 15:10, `cbi.verify@okmock`, 2 screenshots). Show the confirmation form; fix one field by hand. | "Upload up to four screenshots — payment, SMS, chat. Amazon Bedrock Nova Lite reads them into a draft form only. Nothing is trusted until I confirm it — every field is checked and editable. The model never decides what to do." |
| 4 | 1:00–1:20 | Click **Create my 24-hour plan** → dashboard loads with live countdown and steps. Zoom on the countdown. | "The deterministic playbook builds the plan: call 1930, report to your bank, complete the complaint on cybercrime.gov.in before the 24-hour window closes, preserve evidence, and never pay a recovery agent." |
| 5 | 1:20–1:40 | Open **Call 1930**: show "What to tell 1930" list and tap-to-call. Tick "1930 called", type note "Ack no. 123456", save → next step opens, progress updates. Click the **voice button** → hear the Hindi/English readout. | "Each step says exactly what to say and what to keep. Tick a step, add the acknowledgement number, and Amazon Polly reads the next action aloud — useful for a parent." |
| 6 | 1:40–1:55 | Open **Complaint pack** in a new tab from the link: facts, complaint narrative, timeline to the deadline, official sources. Click **Copy complaint text**, then **Print / Save PDF**. | "One click builds a ready-to-paste complaint, the timeline, and a printable pack. A link the son or daughter can share with the rest of the family." |
| 7 | 1:55–2:10 | *(Optional, only if email is verified)* Enter a verified email on the Start page before creating; show the received pack email and one reminder email; cut to **Step Functions** console graph. | "If you add an email, an AWS Step Functions workflow waits for the two milestone steps with task tokens. If 1930 or the portal complaint isn't ticked in time, it sends a reminder and loops until done, the deadline, or the cap." |
| 8 | 2:10–2:25 | Architecture diagram (from README) or slide: Amplify → Lambda Function URL → Bedrock nova-lite + DynamoDB + S3 → Step Functions + SES + Polly. | "On AWS: Amplify Hosting, Lambda Function URL, Bedrock Nova Lite, DynamoDB, a private S3 bucket with 30-day expiry, Step Functions, SES and Polly. One idempotent Python deploy script and a smoke test that checks the live stack." |
| 9 | 2:25–2:40 | Return to dashboard on mobile width, scroll to **How it works** honest limits, then end card: "Pehle 24 — pehle 24 ghante." | "Honest limits: it's a guide, not legal advice, recovery is never guaranteed, and the AI only fills a form. The first 24 hours matter — Pehle 24 makes them count." |

## Recording checklist

- [ ] Fresh incognito window; deployed URL visible in the address bar at least once (or pin it).
- [ ] Sample incident only — **SAMPLE · MOCK** ribbon visible on the screenshots.
- [ ] One continuous take of the happy path if possible: landing → language toggle → sample → confirm → dashboard → tick 1930 → pack copy/print.
- [ ] If SES sandbox: say "currently SES sandbox — emails only go to verified addresses" while showing the email beat, or cut beat 7 and keep runtime ~2:20.
- [ ] Show Step Functions execution RUNNING in the console if permitted (or the Step Functions graph screenshot/GIF in the edit).
- [ ] End card with repo URL (`github.com/manurupan2007/pehle-24`) and "Built with AI coding assistance; runs on AWS".
- [ ] Check audio levels (Polly voice clip audible), captions on, runtime **under 3:00**.

## Copy for the submission description

**Pehle 24 — the first 24 hours after money leaves your account.**
A free, no-login, bilingual (English + Hindi) PWA for Indian families hit by a cyber fraud: upload a few screenshots, confirm the facts, and get an ordered first-24-hours plan — call 1930, alert the bank, complete the complaint on cybercrime.gov.in before the 24-hour window closes, preserve evidence. Includes a live countdown, copy/print/email complaint pack, Hindi/English voice readout, and an AWS Step Functions reminder workflow that waits for the two milestone steps.

**AWS:** Amplify Hosting, Lambda (Function URL), Amazon Bedrock Nova Lite (screenshots → draft JSON only), DynamoDB, S3 (private evidence, 30-day expiry), Step Functions, SES, Polly, CloudWatch.
**Honest limits:** a guide, not legal advice; no recovery guarantee; SES sandbox means emails only go to verified addresses; AI only reads screenshots into a form the user confirms.
**AI tools disclosure:** built with an AI coding agent (OpenCode / DeepSeek V4.1 Flash + MiniMax M3.1 Flash) under human direction, reviewed and verified with 98 backend tests, TypeScript/Vite build, Playwright browser checks and a live AWS smoke test.
