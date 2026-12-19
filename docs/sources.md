# Pehle 24 — official sources

Pehle 24 cites only official Indian government sources for every rule it shows. Each source is linked inside the app (landing safety strip, `/how`, dashboard step cards, complaint pack and reminder emails). Nothing here is legal or financial advice, and no recovery outcome is promised.

## 1. I4C — Cyber Crime FAQ

- **URL:** <https://i4c.mha.gov.in/FAQ.aspx>
- **Publisher:** Indian Cyber Crime Coordination Centre (I4C), Ministry of Home Affairs.
- **Used for:**
  - National Cyber Crime Helpline number **1930** (call first; note the acknowledgement number sent by SMS).
  - The rule that the complaint must be **completed on the portal within 24 hours** using the acknowledgement number received from 1930.
  - Emergency number **112** for immediate danger.
- **Where it appears:** `call_1930` step (`tel:1930`), `portal_complaint` step and deadline framing, complaint pack, reminder emails, `/how` sources list, dashboard footer.

## 2. I4C — NCRP / CFCFRMS

- **URL:** <https://i4c.mha.gov.in/ncrp.aspx>
- **Publisher:** I4C, Ministry of Home Affairs.
- **Used for:** explaining that complaints filed through the National Cyber Crime Reporting Portal feed the Citizen Financial Cyber Fraud Reporting and Management System (CFCFRMS), which connects banks, payment intermediaries and wallets (85+ institutions as stated on the page) so banks can act on a complaint.
- **Why it matters in the UI:** it is the plain-language reason "file the portal complaint and tell your bank" works — and why the app says official follow-up comes only through 1930, cybercrime.gov.in or your bank.
- **Where it appears:** `portal_complaint` and `bank_report` step cards, `/how` sources list, complaint pack "what happens next" framing.

## 3. RBI — Limiting liability of customers in unauthorised electronic banking transactions (6 July 2017)

- **URL:** <https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11040&Mode=0>
- **Publisher:** Reserve Bank of India, Consumer Education and Protection Department.
- **Used for:** the honest liability picture shown in the app:
  - Report unauthorised electronic transactions **immediately / early** so the bank can act; delays can increase the customer's liability.
  - For a **third-party breach** where neither the customer nor the bank is at fault, the customer's **zero liability** applies only if the bank is notified **within 3 working days**.
  - The protection does **not** cover cases where the customer was **tricked into authorising the payment** themselves by sharing an OTP or approving a collect request — the bank may still help, but zero liability should not be promised.
  - Banks must provide a written complaint reference / acknowledgement.
- **Where it appears:** `bank_report` step, "Honest limits" on `/how` and README, pack safety note.

## 4. National Cyber Crime Reporting Portal

- **URL:** <https://www.cybercrime.gov.in/>
- **Publisher:** Government of India.
- **Used for:** the official place to **complete the complaint** (and the destination of the `portal_complaint` step CTA), and the warning that follow-up only comes from official channels — nobody legitimate asks for a fee to recover money.

## 5. Emergency response — 112

- **Mentioned only as the national emergency number** for immediate danger while a fraud is in progress. No separate URL is cited in the app.

---

## Claims we deliberately avoid

- No "zero liability guaranteed", no "we will recover your money", no "refund within X days".
- No invented bank/portal phone numbers other than **1930** and **112** — the app tells the user to call the number printed on their card / in their bank app.
- No legal advice: the app repeats that it is a guide, not a lawyer or financial adviser.

## Source verification notes (for the record)

The four sources above were checked on 19 December 2026 while building Pehle 24. The helpline number 1930, the 24-hour portal completion rule, the CFCFRMS description and the 3-working-day zero-liability / tricked-authorisation caveat are paraphrased as narrowly as possible. URLs are centralised in `server/engine.py` (`SOURCES`) and `web/src/components/Shell.tsx` (`OFFICIAL_SOURCES`).
