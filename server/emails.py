"""Email templates (SES). Plain, calm, no marketing. Includes official facts only."""

from __future__ import annotations

import html as _html
from datetime import datetime, timezone
from typing import Any

from engine import (
    deadline_for,
    format_inr,
    format_ist,
    format_ist_date,
    format_ist_time,
    iso_utc,
    parse_iso,
    to_utc,
    validate_email,
)

IST = timezone.utc


def _esc(s: Any) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


def _layout(title: str, body_html: str, footer: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title></head>
<body style="margin:0;padding:0;background:#f5f0e6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#141a21;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f0e6;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#fffdf8;border:1px solid #e3d9c8;border-radius:16px;overflow:hidden;">
<tr><td style="padding:22px 26px 8px;border-bottom:1px solid #efe7d8;">
<div style="font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#b3330f;font-weight:700;">पहले 24 · Pehle 24</div>
</td></tr>
<tr><td style="padding:22px 26px 8px;font-size:15px;line-height:1.6;color:#141a21;">{body_html}</td></tr>
<tr><td style="padding:16px 26px 24px;font-size:12px;line-height:1.55;color:#6b7280;border-top:1px solid #efe7d8;">{footer}</td></tr>
</table>
</td></tr></table>
</body></html>"""


def _button(href: str, label: str) -> str:
    return (
        f'<a href="{_esc(href)}" style="display:inline-block;background:#d8451f;color:#ffffff;'
        f'text-decoration:none;font-weight:700;font-size:15px;padding:12px 20px;border-radius:12px;">{_esc(label)}</a>'
    )


def _footer_text() -> str:
    return (
        "Pehle 24 is a free guide, not legal or financial advice, and it cannot recover money or guarantee any outcome. "
        "It never asks for OTPs, PINs, CVVs or full card numbers. Official sources: I4C FAQ (i4c.mha.gov.in/FAQ.aspx), "
        "cybercrime.gov.in, RBI circular (6 July 2017)."
    )


def _deadline_line(details: dict[str, Any], now: datetime) -> str:
    deadline = deadline_for(details)
    remaining = int((deadline - to_utc(now)).total_seconds())
    when = f"{format_ist_date(deadline)} at {format_ist_time(deadline)} IST"
    if remaining <= 0:
        return f"<strong>The 24-hour window closed at {_esc(when)}.</strong> File the complaint on cybercrime.gov.in anyway — you can still report."
    h, m = remaining // 3600, (remaining % 3600) // 60
    left = f"{h} h {m} min" if h else f"{m} min"
    return f"Complete your complaint on <strong>cybercrime.gov.in by {_esc(when)}</strong> — <strong>{_esc(left)} left</strong>."


def pack_email(case: dict[str, Any], pack: dict[str, Any], link: str) -> tuple[str, str, str]:
    """(subject, html_body, text_body) for the complaint pack email."""
    details = case.get("details") or {}
    amount = f"₹{format_inr(details.get('amount') or 0)}"
    occurred = parse_iso(details.get("occurred_at")) or to_utc(datetime.now(timezone.utc))
    subject = f"Your Pehle 24 complaint pack — {amount} fraud on {format_ist_date(occurred)}"

    facts_rows = "".join(
        f'<tr><td style="padding:5px 10px 5px 0;color:#6b7280;font-size:13px;white-space:nowrap;vertical-align:top;">{_esc(f["label"])}</td>'
        f'<td style="padding:5px 0;font-weight:600;font-size:14px;">{_esc(f["value"])}</td></tr>'
        for f in pack.get("facts", [])
    )
    tell_items = "".join(
        f'<li style="margin:4px 0;">{_esc(line)}</li>' for line in pack.get("tell1930", [])
    )
    body = f"""
<p style="margin:0 0 14px;font-size:17px;font-weight:700;">Your complaint pack is ready.</p>
<p style="margin:0 0 14px;">{_deadline_line(details, to_utc(datetime.now(timezone.utc)))}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#faf6ee;border:1px solid #e3d9c8;border-radius:12px;padding:14px 16px;margin:0 0 16px;">{facts_rows}</table>
<p style="margin:0 0 6px;font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#b3330f;font-weight:700;">1 · What to tell 1930</p>
<ul style="margin:0 0 16px;padding-left:20px;font-size:14px;line-height:1.55;">{tell_items}</ul>
<p style="margin:0 0 6px;font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#b3330f;font-weight:700;">2 · Paste this on cybercrime.gov.in</p>
<div style="background:#ffffff;border:1px solid #e3d9c8;border-left:4px solid #d8451f;border-radius:10px;padding:14px 16px;font-size:14px;line-height:1.65;margin:0 0 18px;">{_esc(pack.get("narrative", ""))}</div>
<p style="margin:0 0 18px;">{_button(link, "Open your 24-hour plan")}</p>
<p style="margin:0 0 6px;font-size:13px;color:#6b7280;">If you haven’t called 1930 yet, do it now. If you haven’t finished the portal complaint, do it before the deadline above. If someone asks for a fee to “recover” your money, it is a second scam.</p>
"""
    text = (
        f"Your Pehle 24 complaint pack\n\n"
        f"Open your plan: {link}\n\n"
        f"What to tell 1930:\n" + "\n".join(f"- {l}" for l in pack.get("tell1930", [])) + "\n\n"
        f"Paste this on cybercrime.gov.in:\n{pack.get('narrative', '')}\n\n"
        + _footer_text()
    )
    return subject, _layout(subject, body, _footer_text()), text


def reminder_email(case: dict[str, Any], step_id: str, attempt: int, link: str, now: datetime) -> tuple[str, str, str]:
    """Reminder for a still-pending milestone step."""
    details = case.get("details") or {}
    amount = f"₹{format_inr(details.get('amount') or 0)}"
    deadline = deadline_for(details)
    remaining = int((deadline - to_utc(now)).total_seconds())
    passed = remaining <= 0

    if step_id == "call_1930":
        if passed:
            subject = f"Deadline passed — file the complaint on cybercrime.gov.in now ({amount})"
            headline = "The 24-hour window has closed — file the complaint now"
            body_line = (
                "You haven’t marked “1930 called” yet. Even if the window has passed, call <strong>1930</strong> now and "
                "complete the complaint on <strong>cybercrime.gov.in</strong>. You can still report the fraud."
            )
        else:
            h, m = remaining // 3600, (remaining % 3600) // 60
            subject = f"Reminder: call 1930 now — {amount} fraud, {h} h {m} min left"
            headline = "Still pending: call 1930 now"
            body_line = (
                "Call the National Cyber Crime Helpline on <strong>1930</strong> now. Read out the facts from your pack and note the "
                "acknowledgement number you receive by SMS — you need it to complete the complaint on cybercrime.gov.in."
            )
        action = "Call 1930"
    else:
        if passed:
            subject = f"Deadline passed — complete your cybercrime.gov.in complaint now ({amount})"
            headline = "The 24-hour window has closed — file the complaint now"
            body_line = (
                "The 24-hour window to complete your complaint on cybercrime.gov.in has closed. "
                "You can still file it — do it now using your acknowledgement number."
            )
        else:
            h, m = remaining // 3600, (remaining % 3600) // 60
            subject = f"Reminder: complete your cybercrime.gov.in complaint — {h} h {m} min left"
            headline = "Still pending: complete the complaint on cybercrime.gov.in"
            body_line = (
                "Your 24-hour window is closing. Open <strong>cybercrime.gov.in</strong>, enter your acknowledgement number and paste the "
                "complaint text from your pack. Then mark the step done in your plan."
            )
        action = "Open cybercrime.gov.in"

    body = f"""
<p style="margin:0 0 14px;font-size:17px;font-weight:700;">{_esc(headline)}</p>
<p style="margin:0 0 12px;">{body_line}</p>
<p style="margin:0 0 14px;font-size:14px;color:#3d4854;">{_deadline_line(details, now)}</p>
<p style="margin:0 0 18px;">{_button(link, "Open your 24-hour plan")}</p>
<p style="margin:0;font-size:13px;color:#6b7280;">Taken from the facts you confirmed in your case. You are receiving this because you added this email to your Pehle 24 case.</p>
"""
    text = (
        f"{headline}\n\n{body_line}\n\nOpen your plan: {link}\n\n{_footer_text()}"
    )
    return subject, _layout(subject, body, _footer_text()), text


def build_case_link(frontend_url: str, case_id: str, token: str) -> str:
    base = (frontend_url or "").rstrip("/")
    return f"{base}/case/{case_id}#t={token}"


def is_valid_email(value: Any) -> bool:
    return validate_email(value) is not None
