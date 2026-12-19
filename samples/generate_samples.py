#!/usr/bin/env python3
"""Pehle 24 — synthetic sample screenshot generator.

Renders six clearly-labelled ("SAMPLE · MOCK") mock phone screenshots used for
demos and extraction-accuracy checks. Everything here is fictional: MockBank,
MockPay, VM-MockBank, VM-Courier and +91 90000 00001/2/3 do not exist.

Usage:  python3 samples/generate_samples.py
Needs:  Python 3, Playwright for Python, Google Chrome (headless).
Output: 6 PNGs (390x844 CSS px at 2x = 780x1688) written next to this script.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
WIDTH, HEIGHT, SCALE = 390, 844, 2
CHROME_CANDIDATES = (
    "/usr/bin/google-chrome-stable",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
)
RIBBON_TEXT = "SAMPLE · MOCK · NOT A REAL MESSAGE"
WATERMARK_TEXT = "Pehle 24 sample — not a real message"

# ---------------------------------------------------------------------------
# Inline icons (no external assets, no real brand marks)
# ---------------------------------------------------------------------------
ICON = {
    "signal": (
        '<svg width="16" height="12" viewBox="0 0 16 12" aria-hidden="true">'
        '<rect x="0" y="7.6" width="2.9" height="4.4" rx=".9" fill="currentColor"/>'
        '<rect x="4.36" y="5.4" width="2.9" height="6.6" rx=".9" fill="currentColor"/>'
        '<rect x="8.72" y="3" width="2.9" height="9" rx=".9" fill="currentColor"/>'
        '<rect x="13.08" y=".6" width="2.9" height="11.4" rx=".9" fill="currentColor"/></svg>'
    ),
    "wifi": (
        '<svg width="16" height="12" viewBox="0 0 16 12" aria-hidden="true" fill="none" '
        'stroke="currentColor" stroke-width="1.7" stroke-linecap="round">'
        '<path d="M2 5.1a8.6 8.6 0 0 1 12 0"/>'
        '<path d="M4.4 7.6a5.2 5.2 0 0 1 7.2 0"/>'
        '<circle cx="8" cy="10" r="1.3" fill="currentColor" stroke="none"/></svg>'
    ),
    "battery": (
        '<svg width="26" height="13" viewBox="0 0 26 13" aria-hidden="true">'
        '<rect x=".6" y=".6" width="22" height="11.8" rx="3.3" fill="none" '
        'stroke="currentColor" stroke-width="1.2" opacity=".5"/>'
        '<rect x="2.3" y="2.3" width="16.8" height="8.4" rx="1.9" fill="currentColor"/>'
        '<rect x="23.7" y="4.3" width="1.8" height="4.4" rx=".9" fill="currentColor" opacity=".5"/></svg>'
    ),
    "back": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 19l-7-7 7-7"/></svg>'
    ),
    "dots": (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">'
        '<circle cx="12" cy="5.2" r="1.9"/><circle cx="12" cy="12" r="1.9"/>'
        '<circle cx="12" cy="18.8" r="1.9"/></svg>'
    ),
    "video": (
        '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M22.5 7.2l-6.8 4.8 6.8 4.8V7.2z" fill="currentColor" stroke="none"/>'
        '<rect x="1.5" y="5.4" width="14.6" height="13.2" rx="2.6"/></svg>'
    ),
    "phone": (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 '
        '2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8 10a16 16 0 0 0 6 6l1.3-1.3a2 '
        '2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z"/></svg>'
    ),
    "person": (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor">'
        '<circle cx="12" cy="8.2" r="4.1"/>'
        '<path d="M4 20.4c0-4.1 3.6-6.3 8-6.3s8 2.2 8 6.3V21H4v-.6z"/></svg>'
    ),
    "plus": (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>'
    ),
    "mic": (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="9" y="2" width="6" height="12" rx="3"/>'
        '<path d="M5 11a7 7 0 0 0 14 0M12 18.2V21M9 21h6"/></svg>'
    ),
    "send": (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">'
        '<path d="M3.4 20.4l18.2-8.4L3.4 3.6l-.1 6.6 12 1.8-12 1.8z"/></svg>'
    ),
    "emoji": (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9.2"/>'
        '<path d="M8.2 14.2a4.6 4.6 0 0 0 7.6 0"/>'
        '<circle cx="9" cy="9.6" r="1.1" fill="currentColor" stroke="none"/>'
        '<circle cx="15" cy="9.6" r="1.1" fill="currentColor" stroke="none"/></svg>'
    ),
    "camera": (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M22 18.6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8.4a2 2 0 0 1 2-2h3.6l1.9-2.8h5l1.9 2.8H20a2 2 0 0 1 2 2z"/>'
        '<circle cx="12" cy="13" r="3.9"/></svg>'
    ),
    "check": (
        '<svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="#ffffff" '
        'stroke-width="3.1" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M4.6 12.6l4.9 4.9 9.9-11"/></svg>'
    ),
}

# ---------------------------------------------------------------------------
# Shared CSS
# ---------------------------------------------------------------------------
BASE_CSS = """
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
html,body{width:390px;height:844px;overflow:hidden}
body{font-family:"Noto Sans","Noto Sans Devanagari","Fira Sans","Carlito","DejaVu Sans",sans-serif;
  background:#ffffff;color:#0f172a;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;font-size:15px}
.screen{position:relative;width:390px;height:844px;display:flex;flex-direction:column;overflow:hidden;background:#ffffff}
.screen.dark{background:#1f2c34;color:#e9edef}
.screen.pay{background:linear-gradient(180deg,#eefbf3 0%,#ffffff 33%)}

/* ---------- status bar ---------- */
.statusbar{flex:none;height:38px;display:flex;align-items:center;justify-content:space-between;
  padding:5px 18px 0 22px;font-size:14px;font-weight:700;letter-spacing:.01em;position:relative;z-index:50}
.statusbar .side{display:flex;align-items:center;gap:6px}
.statusbar .carrier{font-size:10.5px;font-weight:700;opacity:.55;letter-spacing:.05em;margin-right:2px;text-transform:uppercase}

/* ---------- SAMPLE · MOCK ribbon ---------- */
.ribbon{flex:none;height:26px;position:relative;z-index:60;display:flex;align-items:center;justify-content:center;
  gap:9px;background:#0f172a;color:#fcd34d;font-size:10.5px;font-weight:800;letter-spacing:.17em;
  text-transform:uppercase;border-bottom:1.5px solid #f59e0b;white-space:nowrap}
.ribbon i{display:block;width:5px;height:5px;border-radius:50%;background:#fbbf24}

/* ---------- repeated watermark tiles ---------- */
.wm{position:absolute;left:50%;top:50%;width:1100px;height:1300px;margin-left:-550px;margin-top:-650px;
  transform:rotate(-24deg);z-index:40;display:flex;flex-direction:column;justify-content:space-between;
  overflow:hidden;pointer-events:none;user-select:none}
.wm span{display:block;white-space:nowrap;font-size:12px;line-height:1;font-weight:700;letter-spacing:.13em;
  text-transform:uppercase;color:rgba(15,23,42,.07)}
.dark .wm span{color:rgba(255,255,255,.075)}

/* ---------- app bar ---------- */
.appbar{flex:none;display:flex;align-items:center;gap:10px;padding:9px 12px 9px 8px;
  background:#ffffff;border-bottom:1px solid #e5e8ed;position:relative;z-index:20}
.dark .appbar{background:#1f2c34;border-bottom-color:#2c3b44}
.appbar .back{flex:none;width:26px;height:26px;display:flex;align-items:center;justify-content:center;color:#334155}
.dark .appbar .back{color:#e9edef}
.avatar{flex:none;width:40px;height:40px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  font-size:13.5px;font-weight:800;letter-spacing:.02em}
.av-bank{background:#dbeafe;color:#1e40af}
.av-courier{background:#ffedd5;color:#9a3412}
.av-teal{background:#ccfbf1;color:#0f766e}
.av-sil{background:#cbd5e1;color:#64748b}
.dark .av-sil{background:#37474f;color:#b0bec5}
.titles{flex:1;min-width:0}
.titles .name{font-size:15.5px;font-weight:700;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.titles .sub{font-size:12px;line-height:1.3;color:#64748b;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dark .titles .sub{color:#8696a0}
.titles .vtag{color:#16a34a;font-weight:700;font-size:13px}
.dark .titles .vtag{color:#4ade80}
.actions{flex:none;display:flex;align-items:center;gap:13px;color:#475569}
.dark .actions{color:#aebac1}

/* ---------- chat areas ---------- */
.chat{flex:1;min-height:0;display:flex;flex-direction:column;gap:8px;padding:12px 11px 10px;
  overflow:hidden;position:relative;z-index:5}
.wa-light{background-color:#efeae2;
  background-image:radial-gradient(rgba(126,106,76,.085) 1.7px,transparent 1.8px),
                   radial-gradient(rgba(126,106,76,.055) 1.3px,transparent 1.4px);
  background-size:36px 36px,36px 36px;background-position:0 0,18px 18px}
.wa-dark{background-color:#0b141a;
  background-image:radial-gradient(rgba(255,255,255,.042) 1.7px,transparent 1.8px),
                   radial-gradient(rgba(255,255,255,.026) 1.3px,transparent 1.4px);
  background-size:36px 36px,36px 36px;background-position:0 0,18px 18px}
.sms-thread{background:#ffffff;gap:9px;padding:13px 14px 10px}

/* day / time chips */
.daychip{align-self:center;font-size:11.5px;font-weight:700;letter-spacing:.02em;color:#64748b;
  background:rgba(255,255,255,.9);padding:4px 12px;border-radius:99px;box-shadow:0 1px 1px rgba(0,0,0,.06)}
.sms-thread .daychip{background:#eef1f5;color:#6b7787;box-shadow:none}
.wa-dark .daychip{background:#182229;color:#8696a0;box-shadow:none}

/* bubbles */
.row{display:flex;width:100%}
.row.in{justify-content:flex-start}
.row.out{justify-content:flex-end}
.bubble{max-width:84%;padding:8px 11px;border-radius:15px;font-size:15px;line-height:1.37;
  box-shadow:0 1px .7px rgba(0,0,0,.1);overflow-wrap:break-word}
.row.in .bubble{border-top-left-radius:5px}
.row.out .bubble{border-top-right-radius:5px}
.sms-thread .row.in .bubble{background:#edf0f4;color:#0f172a}
.sms-thread .row.out .bubble{background:#0b57d0;color:#ffffff}
.wa-light .row.in .bubble{background:#ffffff;color:#111b21}
.wa-light .row.out .bubble{background:#d9fdd3;color:#111b21}
.wa-light .row.out.grey .bubble{background:#d6dce1;color:#111b21}
.wa-dark .row.in .bubble{background:#202c33;color:#e9edef}
.bubble .t{display:inline-block;margin-left:8px;font-size:10.5px;font-weight:600;letter-spacing:.02em;
  color:#667781;white-space:nowrap;transform:translateY(1px)}
.wa-dark .bubble .t{color:#8696a0}

/* system call entry */
.callsys{align-self:center;display:flex;align-items:center;gap:8px;background:#182229;color:#aebac1;
  font-size:12.5px;font-weight:600;letter-spacing:.01em;padding:6px 14px 6px 12px;border-radius:99px}
.callsys svg{width:16px;height:16px;color:#8696a0}

/* ---------- compose bars ---------- */
.compose{flex:none;display:flex;align-items:center;gap:8px;padding:8px 10px;background:#ffffff;
  border-top:1px solid #e9ecf1;position:relative;z-index:20}
.dark .compose{background:#1f2c34;border-top-color:#2c3b44}
.circle-btn{flex:none;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;
  justify-content:center;background:#eef1f5;color:#475569}
.pill{flex:1;height:40px;border-radius:99px;background:#f1f3f6;display:flex;align-items:center;gap:8px;
  padding:0 14px;color:#8792a2;font-size:14.5px;font-weight:500}
.pill .ph{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pill .inicon{display:flex;color:#7a8698}
.wa-compose{padding:6px 8px 4px;border-top:0}
.wa-compose .pill{background:#ffffff;height:42px;padding:0 10px 0 8px;color:#8696a0;
  box-shadow:0 1px 2px rgba(0,0,0,.12)}
.wa-compose .pill .inicon{color:#8696a0}
.wa-compose .circle-btn{width:42px;height:42px;background:#00a884;color:#ffffff}
.dark .wa-compose .pill{background:#2a3942;color:#8696a0;box-shadow:none}

/* ---------- gesture bar ---------- */
.gesture{flex:none;height:20px;display:flex;align-items:center;justify-content:center;position:relative;z-index:20}
.gesture i{display:block;width:112px;height:4px;border-radius:99px;background:rgba(15,23,42,.3)}
.dark .gesture i{background:rgba(255,255,255,.5)}

/* ---------- MockPay success screen ---------- */
.paybrand{flex:none;display:flex;align-items:center;justify-content:center;gap:9px;padding:16px 0 2px;
  position:relative;z-index:5}
.paybrand .mark{width:30px;height:30px;border-radius:9px;background:#1d4ed8;color:#ffffff;font-size:19px;
  font-weight:800;display:flex;align-items:center;justify-content:center;line-height:1}
.paybrand .brandname{font-size:20px;font-weight:800;color:#1e3a8a;letter-spacing:-.2px}
.paybody{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  padding:6px 24px 46px;position:relative;z-index:5}
.tickring{width:96px;height:96px;border-radius:50%;background:#dcfce7;display:flex;align-items:center;justify-content:center}
.tick{width:72px;height:72px;border-radius:50%;background:#16a34a;display:flex;align-items:center;
  justify-content:center;box-shadow:0 6px 16px rgba(22,163,74,.28)}
.paytitle{margin-top:16px;font-size:21px;font-weight:800;letter-spacing:-.2px;color:#0f172a}
.payamt{margin-top:2px;font-size:38px;font-weight:800;letter-spacing:-.7px;color:#0f172a}
.paidto{margin-top:15px;text-align:center;background:#f1f5f9;border:1px solid #e2e8f0;border-radius:16px;
  padding:9px 22px 10px;min-width:286px}
.paidto .lbl{font-size:10.5px;font-weight:800;letter-spacing:.14em;color:#64748b}
.paidto .payee{margin-top:2px;font-size:16.5px;font-weight:700;color:#0f172a}
.receipt{margin-top:13px;width:100%;background:#ffffff;border:1px solid #e5e9f0;border-radius:16px;
  padding:12px 14px;display:flex;flex-direction:column;gap:6px;box-shadow:0 2px 8px rgba(15,23,42,.04)}
.receipt .rline{font-size:14.5px;line-height:1.45;color:#0f172a;text-align:center}
.receipt .rk{color:#64748b;font-weight:600}
.receipt b{font-weight:700}
.donebtn{margin-top:18px;width:100%;height:50px;border-radius:14px;background:#16a34a;color:#ffffff;
  font-size:16px;font-weight:800;display:flex;align-items:center;justify-content:center;letter-spacing:.01em;
  box-shadow:0 6px 14px rgba(22,163,74,.22)}
/* keep key tokens (amounts, dates, IDs, URLs) on one line so they OCR cleanly */
.nw{white-space:nowrap}
"""

# ---------------------------------------------------------------------------
# Reusable fragments
# ---------------------------------------------------------------------------
def status_bar(time_text: str) -> str:
    return (
        '<div class="statusbar">'
        f'<div class="side"><span>{time_text}</span></div>'
        '<div class="side">'
        '<span class="carrier">MockTel</span>'
        f'{ICON["signal"]}{ICON["wifi"]}{ICON["battery"]}'
        "</div></div>"
    )


RIBBON = f'<div class="ribbon"><i></i>{RIBBON_TEXT}<i></i></div>'


def watermark() -> str:
    row = f"{WATERMARK_TEXT}&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;" * 3
    rows = "\n".join(f"<span>{row}</span>" for _ in range(26))
    return f'<div class="wm" aria-hidden="true">{rows}</div>'


GESTURE = '<div class="gesture"><i></i></div>'

SMS_COMPOSE = (
    '<div class="compose">'
    f'<div class="circle-btn">{ICON["plus"]}</div>'
    '<div class="pill"><span class="ph">Text message</span></div>'
    f'<div class="circle-btn" style="background:#e0ecff;color:#0b57d0">{ICON["send"]}</div>'
    "</div>"
)

WA_COMPOSE = (
    '<div class="compose wa-compose">'
    '<div class="pill">'
    f'<span class="inicon">{ICON["emoji"]}</span>'
    '<span class="ph">Message</span>'
    f'<span class="inicon">{ICON["camera"]}</span>'
    "</div>"
    f'<div class="circle-btn">{ICON["mic"]}</div>'
    "</div>"
)


def nw(text: str, tokens: list[str]) -> str:
    """Wrap key tokens in a nowrap span so they never split across lines."""
    for token in sorted(tokens, key=len, reverse=True):
        text = text.replace(token, f'<span class="nw">{token}</span>', 1)
    return text


def sms_row(text: str, side: str = "in") -> str:
    return f'<div class="row {side}"><div class="bubble">{text}</div></div>'


def wa_row(text: str, side: str = "in", time: str = "", extra: str = "") -> str:
    stamp = f'<span class="t">{time}</span>' if time else ""
    return f'<div class="row {side} {extra}"><div class="bubble">{text}{stamp}</div></div>'


def screen(body: str, screen_class: str = "", dark: bool = False, time_text: str = "15:10") -> str:
    dark_cls = "dark" if dark else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Pehle 24 — synthetic sample</title>
<style>{BASE_CSS}</style>
</head>
<body>
<div class="screen {screen_class} {dark_cls}">
{status_bar(time_text)}
{RIBBON}
{body}
{watermark()}
</div>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------
BANK_SMS_HEADER = f"""<header class="appbar">
  <div class="back">{ICON["back"]}</div>
  <div class="avatar av-bank">MB</div>
  <div class="titles"><div class="name">VM-MockBank</div><div class="sub">SMS · Today</div></div>
  <div class="actions">{ICON["dots"]}</div>
</header>"""

COURIER_SMS_HEADER = f"""<header class="appbar">
  <div class="back">{ICON["back"]}</div>
  <div class="avatar av-courier">VC</div>
  <div class="titles"><div class="name">VM-Courier</div><div class="sub">SMS · Today</div></div>
  <div class="actions">{ICON["dots"]}</div>
</header>"""


def build_screens() -> list[dict]:
    return [
        {
            "file": "digital-arrest-1-bank-sms.png",
            "dark": False,
            "time": "15:10",
            "html": screen(
                BANK_SMS_HEADER
                + f"""<main class="chat sms-thread">
  <div class="daychip">Today · 15:02</div>
  {sms_row("Never share your OTP or PIN with anyone. -MockBank")}
  <div class="daychip">Today · 15:10</div>
  {sms_row(nw("Rs.49,000.00 debited from A/c XX4321 on 19-12-26 at 15:10 to UPI ID cbi.verify@okmock (UPI Ref 618234567890). Not you? Call MockBank 1800-000-000. -MockBank", ["Rs.49,000.00", "XX4321", "19-12-26", "cbi.verify@okmock", "618234567890", "1800-000-000"]))}
</main>"""
                + SMS_COMPOSE
                + GESTURE,
                time_text="15:10",
            ),
            "must": [
                "VM-MockBank",
                "Never share your OTP or PIN with anyone. -MockBank",
                "Rs.49,000.00 debited from A/c XX4321 on 19-12-26 at 15:10 to UPI ID "
                "cbi.verify@okmock (UPI Ref 618234567890). Not you? Call MockBank 1800-000-000. -MockBank",
            ],
        },
        {
            "file": "digital-arrest-2-video-call-chat.png",
            "dark": True,
            "time": "22:19",
            "html": screen(
                f"""<header class="appbar">
  <div class="back">{ICON["back"]}</div>
  <div class="avatar av-sil">{ICON["person"]}</div>
  <div class="titles"><div class="name">CBI Officer <span class="vtag">(Verified)</span></div><div class="sub">+91 90000 00001</div></div>
  <div class="actions">{ICON["video"]}{ICON["phone"]}{ICON["dots"]}</div>
</header>"""
                + f"""<main class="chat wa-dark">
  <div class="callsys">{ICON["video"]}<span>Video call · 22:14</span></div>
  {wa_row("You are under digital arrest. Do not disconnect or tell anyone.", "in", "22:15")}
  {wa_row(nw("For verification, transfer Rs 49,000 to UPI ID cbi.verify@okmock. It will be refunded in 30 minutes.", ["Rs 49,000", "cbi.verify@okmock"]), "in", "22:16")}
  {wa_row(nw("Keep this confidential. Case diary number 4471/MOCK.", ["4471/MOCK"]), "in", "22:17")}
</main>"""
                + WA_COMPOSE
                + GESTURE,
                dark=True,
                time_text="22:19",
            ),
            "must": [
                "CBI Officer (Verified)",
                "+91 90000 00001",
                "Video call · 22:14",
                "You are under digital arrest. Do not disconnect or tell anyone.",
                "For verification, transfer Rs 49,000 to UPI ID cbi.verify@okmock. It will be refunded in 30 minutes.",
                "Keep this confidential. Case diary number 4471/MOCK.",
            ],
        },
        {
            "file": "refund-scam-1-payment.png",
            "dark": False,
            "time": "11:25",
            "html": screen(
                f"""<header class="paybrand">
  <div class="mark">₹</div><div class="brandname">MockPay</div>
</header>
<main class="paybody">
  <div class="tickring"><div class="tick">{ICON["check"]}</div></div>
  <div class="paytitle">Payment successful</div>
  <div class="payamt">₹12,499</div>
  <div class="paidto"><div class="lbl">PAID TO</div><div class="payee">refund.desk@okmock</div></div>
  <div class="receipt">
    <div class="rline"><span class="rk">UTR:</span> <b>445198230117</b></div>
    <div class="rline"><b>19 Dec 2026, 11:25 AM</b></div>
    <div class="rline"><span class="rk">From:</span> <b>MockBank A/c XX4321</b></div>
  </div>
  <div class="donebtn">Done</div>
</main>"""
                + GESTURE,
                screen_class="pay",
                time_text="11:25",
            ),
            "must": [
                "MockPay",
                "Payment successful",
                "₹12,499",
                "refund.desk@okmock",
                "UTR: 445198230117",
                "19 Dec 2026, 11:25 AM",
                "From: MockBank A/c XX4321",
            ],
        },
        {
            "file": "refund-scam-2-whatsapp-chat.png",
            "dark": False,
            "time": "11:26",
            "html": screen(
                f"""<header class="appbar">
  <div class="back">{ICON["back"]}</div>
  <div class="avatar av-teal">CR</div>
  <div class="titles"><div class="name">Courier Refund Help</div><div class="sub">+91 90000 00002</div></div>
  <div class="actions">{ICON["video"]}{ICON["phone"]}{ICON["dots"]}</div>
</header>"""
                + f"""<main class="chat wa-light">
  <div class="daychip">Today</div>
  {wa_row(nw("Dear customer, your parcel refund of Rs 12,499 is ready.", ["Rs 12,499"]), "in", "11:24")}
  {wa_row(nw("Open mock-refund.example/pay and enter UPI PIN to receive the refund.", ["mock-refund.example/pay", "UPI PIN"]), "in", "11:25")}
  {wa_row("Done, I entered the PIN.", "out", "11:26", "grey")}
</main>"""
                + WA_COMPOSE
                + GESTURE,
                time_text="11:26",
            ),
            "must": [
                "Courier Refund Help",
                "+91 90000 00002",
                "Dear customer, your parcel refund of Rs 12,499 is ready.",
                "Open mock-refund.example/pay and enter UPI PIN to receive the refund.",
                "Done, I entered the PIN.",
            ],
        },
        {
            "file": "card-otp-1-bank-sms.png",
            "dark": False,
            "time": "09:05",
            "html": screen(
                BANK_SMS_HEADER
                + f"""<main class="chat sms-thread">
  <div class="daychip">Today · 09:02</div>
  {sms_row(nw("OTP 482913 is your OTP for a transaction of Rs 8,750.00. Never share it with anyone. -MockBank", ["482913", "Rs 8,750.00"]))}
  <div class="daychip">Today · 09:05</div>
  {sms_row(nw("Rs.8,750.00 spent on your MockBank Card XX7654 at ELECTRO MART on 19-12-26 at 09:05. OTP 482913 shared for this transaction. Not you? Call MockBank 1800-000-000. -MockBank", ["Rs.8,750.00", "XX7654", "ELECTRO MART", "19-12-26", "482913", "1800-000-000"]))}
</main>"""
                + SMS_COMPOSE
                + GESTURE,
                time_text="09:05",
            ),
            "must": [
                "VM-MockBank",
                "OTP 482913 is your OTP for a transaction of Rs 8,750.00. Never share it with anyone. -MockBank",
                "Rs.8,750.00 spent on your MockBank Card XX7654 at ELECTRO MART on 19-12-26 at 09:05. "
                "OTP 482913 shared for this transaction. Not you? Call MockBank 1800-000-000. -MockBank",
            ],
        },
        {
            "file": "card-otp-2-sms-thread.png",
            "dark": False,
            "time": "09:07",
            "html": screen(
                COURIER_SMS_HEADER
                + f"""<main class="chat sms-thread">
  <div class="daychip">Today · 09:06</div>
  {sms_row(nw("Your parcel is held at the warehouse. Pay Rs 8,750 clearance fee here: mock-courier.example/pay", ["Rs 8,750", "mock-courier.example/pay"]))}
  {sms_row(nw("Share OTP 482913 with the delivery agent to confirm your address.", ["482913"]))}
  <div class="daychip">Today · 09:07</div>
  {sms_row(nw("Sent: 482913 to +91 90000 00003", ["482913", "+91 90000 00003"]), "out")}
</main>"""
                + SMS_COMPOSE
                + GESTURE,
                time_text="09:07",
            ),
            "must": [
                "VM-Courier",
                "Your parcel is held at the warehouse. Pay Rs 8,750 clearance fee here: mock-courier.example/pay",
                "Share OTP 482913 with the delivery agent to confirm your address.",
                "Sent: 482913 to +91 90000 00003",
            ],
        },
    ]


# ---------------------------------------------------------------------------
# Verification helpers
# ---------------------------------------------------------------------------
LAYOUT_CHECK_JS = """() => {
  const vw = window.innerWidth, vh = window.innerHeight, bad = [];
  const sel = '.bubble,.daychip,.callsys,.payee,.receipt,.payamt,.paytitle,.donebtn,.paidto,'
            + '.appbar,.compose,.brandname,.ribbon,.titles .name,.titles .sub';
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (r.left < -0.5 || r.right > vw + 0.5 || r.top < -0.5 || r.bottom > vh + 0.5) {
      bad.push('out of viewport: ' + el.className + ' :: ' + el.textContent.trim().slice(0, 48));
    }
    if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0) {
      bad.push('clipped horizontally: ' + el.className + ' :: ' + el.textContent.trim().slice(0, 48));
    }
  }
  const compose = document.querySelector('.compose');
  if (compose) {
    const ct = compose.getBoundingClientRect().top;
    for (const el of document.querySelectorAll('.chat > *')) {
      const r = el.getBoundingClientRect();
      if (r.bottom > ct + 0.5) {
        bad.push('overlaps compose: ' + el.className + ' :: ' + el.textContent.trim().slice(0, 48));
      }
    }
  }
  // the diagonal watermark layer must be intentionally oversized and clipped
  const wm = document.querySelector('.wm');
  if (!wm) {
    bad.push('missing watermark layer');
  } else {
    const r = wm.getBoundingClientRect();
    if (r.left > 0 || r.top > 0 || r.right < vw || r.bottom < vh) {
      bad.push('watermark does not cover the screen');
    }
    if (!wm.querySelector('span')) bad.push('watermark has no tiles');
  }
  return bad;
}"""


def find_chrome() -> str:
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise SystemExit("Google Chrome not found. Install Chrome or edit CHROME_CANDIDATES.")


def main() -> int:
    chrome = find_chrome()
    screens = build_screens()
    written: list[Path] = []
    problems: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=chrome,
            headless=True,
            args=["--hide-scrollbars", "--force-color-profile=srgb", "--disable-lcd-text"],
        )
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            device_scale_factor=SCALE,
        )
        page = context.new_page()
        for item in screens:
            page.set_content(item["html"], wait_until="load")
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_timeout(80)

            visible = page.inner_text("body")
            for needle in item["must"]:
                if needle not in visible:
                    problems.append(f'{item["file"]}: missing text {needle!r}')
            for issue in page.evaluate(LAYOUT_CHECK_JS):
                problems.append(f'{item["file"]}: {issue}')

            out_path = HERE / item["file"]
            page.screenshot(path=str(out_path), type="png", full_page=False)
            written.append(out_path)
        context.close()
        browser.close()

    if problems:
        print("LAYOUT/TEXT VERIFICATION FAILED:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(f"Rendered {len(written)} screenshots with {chrome}:")
    for path in written:
        print(f"  {path.name:42s} {path.stat().st_size / 1024:6.1f} KB")

    expected_file = HERE / "expected.json"
    if expected_file.exists():
        data = json.loads(expected_file.read_text(encoding="utf-8"))
        missing = [
            name
            for scenario in data.values()
            for name in scenario["files"]
            if not (HERE / name).exists()
        ]
        if missing:
            print(f"expected.json references missing files: {missing}", file=sys.stderr)
            return 1
        print(f"expected.json OK ({len(data)} scenarios, all referenced files present)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
