# Pehle 24 — synthetic sample screenshots
All PNGs here are 100% synthetic mock screens rendered by `generate_samples.py` (HTML → Chrome, 390×844 @2x); none is a real bank, chat, or payment screen.
Every image carries a "SAMPLE · MOCK" ribbon plus a repeated "Pehle 24 sample — not a real message" watermark, and uses only fictional entities (MockBank, MockPay, +91 90000 0000x).
Regenerate with: `python3 samples/generate_samples.py` (Python 3 + Playwright + `/usr/bin/google-chrome-stable`).
`expected.json` holds the expected extracted fields per scenario — never put real victim data, real OTPs, or real screenshots in this folder.
