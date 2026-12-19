"""Pehle 24 — deterministic core.

Everything the user sees as an "action" is decided here, by plain Python.
The LLM (if any) only fills a form; it never chooses steps, never writes copy.
Pure standard library so the same module runs in Lambda and in tests.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
UTC = timezone.utc

INCIDENT_TYPES = ("upi", "bank_transfer", "card", "other")
CHANNELS = ("call", "whatsapp", "sms", "app", "link", "other")
MAX_AMOUNT = 10_000_000_000  # ₹100 crore sanity ceiling
MAX_SUSPECTS = 8
STEP_NOTE_MAX = 80

PHASE_LABELS: dict[str, dict[str, str]] = {
    "now": {"en": "Do now", "hi": "अभी करें"},
    "within_24h": {"en": "Before the 24-hour deadline", "hi": "24 घंटे की समय-सीमा से पहले"},
    "always": {"en": "Don't skip", "hi": "इन्हें न छोड़ें"},
}

INCIDENT_TYPE_LABELS: dict[str, dict[str, str]] = {
    "upi": {"en": "UPI transfer", "hi": "UPI ट्रांसफर"},
    "bank_transfer": {"en": "Bank transfer (NEFT / IMPS / RTGS)", "hi": "बैंक ट्रांसफर (NEFT / IMPS / RTGS)"},
    "card": {"en": "Card transaction", "hi": "कार्ड ट्रांज़ैक्शन"},
    "other": {"en": "Something else", "hi": "कुछ और"},
}

CHANNEL_LABELS: dict[str, dict[str, str]] = {
    "call": {"en": "Phone or video call", "hi": "फ़ोन या वीडियो कॉल"},
    "whatsapp": {"en": "WhatsApp", "hi": "व्हाट्सऐप"},
    "sms": {"en": "SMS", "hi": "SMS"},
    "app": {"en": "App or website", "hi": "ऐप या वेबसाइट"},
    "link": {"en": "Link", "hi": "लिंक"},
    "other": {"en": "Other", "hi": "अन्य"},
}

SOURCES: list[dict[str, str]] = [
    {
        "id": "i4c_faq",
        "short": "I4C FAQ",
        "label": "I4C — Cyber Crime FAQ (helpline 1930 and the 24-hour portal completion rule)",
        "url": "https://i4c.mha.gov.in/FAQ.aspx",
    },
    {
        "id": "i4c_ncrp",
        "short": "I4C NCRP",
        "label": "I4C — NCRP / CFCFRMS (85 banks, payment intermediaries and wallets connected)",
        "url": "https://i4c.mha.gov.in/ncrp.aspx",
    },
    {
        "id": "rbi_2017",
        "short": "RBI circular (2017)",
        "label": "RBI — Limiting liability of customers in unauthorised electronic banking transactions",
        "url": "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11040&Mode=0",
    },
    {
        "id": "cybercrime_portal",
        "short": "cybercrime.gov.in",
        "label": "National Cyber Crime Reporting Portal",
        "url": "https://www.cybercrime.gov.in/",
    },
]


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

_MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_MONTHS_HI = [
    "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
]


def format_inr(amount: int | float) -> str:
    """Indian digit grouping: 1234567 -> 12,34,567."""
    n = int(round(float(amount)))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(IST)


def format_ist_date(dt: datetime, lang: str = "en") -> str:
    d = to_ist(dt)
    months = _MONTHS_HI if lang == "hi" else _MONTHS_EN
    return f"{d.day} {months[d.month - 1]} {d.year}"


def format_ist_time(dt: datetime) -> str:
    d = to_ist(dt)
    hour = d.hour % 12 or 12
    ampm = "AM" if d.hour < 12 else "PM"
    return f"{hour}:{d.minute:02d} {ampm}"


def format_ist(dt: datetime, lang: str = "en") -> str:
    if lang == "hi":
        return f"{format_ist_date(dt, 'hi')} को {format_ist_time(dt)} बजे"
    return f"{format_ist_date(dt, 'en')} at {format_ist_time(dt)} IST"


def iso_utc(dt: datetime) -> str:
    return to_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_iso(value: Any) -> datetime | None:
    """Parse ISO-ish datetime. Naive values are treated as IST (the user's clock)."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(UTC)


def now_utc() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Masking (OTP, PIN, CVV, card numbers, Aadhaar, labelled account numbers)
# ---------------------------------------------------------------------------

_SECRET_LABEL_RE = re.compile(
    r"(?i)\b(otp|pin|cvv|cvc|password|passcode|pass\s+code)\b"
    r"(\s*(?:is|was|:|=|-)?\s*)(\d{3,8})\b"
)
_SECRET_AFTER_RE = re.compile(
    r"(?i)\b(\d{4,8})(\s+(?:is\s+(?:your|the)\s+)?)(otp|pin|cvv|cvc|password|passcode)\b"
)
# Alphanumeric passwords, e.g. "password is hunter2" or "password: BlueTiger!".
# Skip common filler words so "password was not shared" isn't mangled.
_PASSWORD_RE = re.compile(
    r"(?i)\b(password|passcode|pass\s+code)\b(\s*(?:is|was|:|=|-)\s*)"
    r"(?!(?:not|no|never|a|an|the|my|your|our|his|her|their|it|this|that|here|there|"
    r"changed|reset|shared|safe|secure|hidden|saved|updated|same|different|any|some)\b)"
    r"([A-Za-z0-9!@#$%^&*._\-+=]{4,64})\b"
)
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{4}(?!\d)")
_AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)")
_ACCT_RE = re.compile(
    r"(?i)\b((?:a/c|ac|acct|account)(?:\s*(?:no\.?|number))?\s*(?:[:#-]|is)?\s*)(\d{9,18})\b"
)
_LONG_DIGITS_RE = re.compile(r"(?<!\d)\d{13,19}(?!\d)")


def mask_sensitive(text: str) -> str:
    """Mask secrets and long financial identifiers in free text. Keeps last 4 where useful."""
    if not isinstance(text, str) or not text:
        return ""

    def _secret(m: re.Match[str]) -> str:
        return f"{m.group(1)}: ••••"

    def _secret_after(m: re.Match[str]) -> str:
        return f"••••{m.group(2)}{m.group(3)}"

    def _card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return f"•••• •••• •••• {digits[-4:]}"

    def _aadhaar(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return f"•••• •••• {digits[-4:]}"

    def _acct(m: re.Match[str]) -> str:
        return f"{m.group(1)}••••{m.group(2)[-4:]}"

    def _long(m: re.Match[str]) -> str:
        return f"••••{m.group(0)[-4:]}"

    out = _SECRET_LABEL_RE.sub(_secret, text)
    out = _SECRET_AFTER_RE.sub(_secret_after, out)
    out = _PASSWORD_RE.sub(lambda m: f"{m.group(1)}: ••••", out)
    out = _CARD_RE.sub(_card, out)
    out = _AADHAAR_RE.sub(_aadhaar, out)
    out = _ACCT_RE.sub(_acct, out)
    out = _LONG_DIGITS_RE.sub(_long, out)
    return out


def clean_note(note: Any, limit: int = STEP_NOTE_MAX) -> str | None:
    if note is None:
        return None
    if not isinstance(note, str):
        note = str(note)
    s = re.sub(r"\s+", " ", note).strip()
    if not s:
        return None
    s = mask_sensitive(s)[:limit].strip()
    return s or None


# ---------------------------------------------------------------------------
# Validation of user-confirmed details
# ---------------------------------------------------------------------------

def _as_int_money(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        n = float(value)
    elif isinstance(value, str):
        cleaned = re.sub(r"[₹,\s]", "", value).replace("Rs.", "").replace("Rs", "").replace("INR", "")
        if not cleaned or not re.fullmatch(r"\d+(?:\.\d{1,2})?", cleaned):
            return None
        n = float(cleaned)
    else:
        return None
    if n != n or n <= 0:  # NaN or non-positive
        return None
    return int(round(n))


def _clean_suspects(value: Any) -> list[str]:
    raw: list[Any]
    if value is None:
        raw = []
    elif isinstance(value, str):
        raw = re.split(r"[\n,;]+", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if item is None:
            continue
        s = re.sub(r"\s+", " ", str(item)).strip(" \t-–—•")
        if not s:
            continue
        s = mask_sensitive(s)[:120].strip()
        key = s.lower()
        if key and key not in seen:
            seen.add(key)
            out.append(s)
        if len(out) >= MAX_SUSPECTS:
            break
    return out


def validate_details(raw: Any, now: datetime | None = None) -> tuple[dict[str, Any], list[dict[str, str]], list[dict[str, str]]]:
    """Validate a raw incident form.

    Returns (clean_details, errors, warnings). If errors is non-empty, clean_details
    still contains whatever could be parsed but must not be persisted.
    """
    now = to_utc(now or now_utc())
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    if not isinstance(raw, dict):
        return {}, [{"field": "form", "code": "invalid", "message": "Details must be an object."}], []

    # incident_type
    itype = str(raw.get("incident_type") or "").strip().lower()
    if itype not in INCIDENT_TYPES:
        errors.append({"field": "incident_type", "code": "required", "message": "Choose what kind of payment it was."})
        itype_clean = "other"
    else:
        itype_clean = itype

    # amount
    amount = _as_int_money(raw.get("amount"))
    if amount is None:
        errors.append({"field": "amount", "code": "required", "message": "Enter the amount that left the account."})
    elif amount <= 0 or amount > MAX_AMOUNT:
        errors.append({"field": "amount", "code": "range", "message": "Enter an amount between ₹1 and ₹1,000 crore."})
        amount = None

    # occurred_at
    occurred = parse_iso(raw.get("occurred_at"))
    if occurred is None:
        errors.append({"field": "occurred_at", "code": "required", "message": "Enter when the money left."})
    elif occurred > now + timedelta(minutes=15):
        errors.append({"field": "occurred_at", "code": "future", "message": "That time is in the future. Check the date and time."})
    elif occurred < now - timedelta(days=3650):
        errors.append({"field": "occurred_at", "code": "too_old", "message": "That date is more than 10 years ago. Check it."})

    # utr
    utr_raw = raw.get("utr")
    utr: str | None = None
    if utr_raw is not None and str(utr_raw).strip():
        candidate = re.sub(r"[\s\-]", "", str(utr_raw)).upper()
        if re.fullmatch(r"[A-Z0-9]{6,30}", candidate):
            utr = candidate
        else:
            warnings.append({"field": "utr", "code": "dropped", "message": "The UTR / reference looks unusual, so it was left out."})

    # payee / bank
    payee_raw = raw.get("payee")
    payee = None
    if payee_raw is not None and str(payee_raw).strip():
        payee = mask_sensitive(re.sub(r"\s+", " ", str(payee_raw)).strip())[:120].strip() or None

    bank_raw = raw.get("bank")
    bank = None
    if bank_raw is not None and str(bank_raw).strip():
        bank = re.sub(r"\s+", " ", str(bank_raw)).strip()[:80] or None

    suspects = _clean_suspects(raw.get("suspects"))

    channel_raw = raw.get("channel")
    channel = None
    if channel_raw is not None:
        c = str(channel_raw).strip().lower()
        channel = c if c in CHANNELS else None

    cred = bool(raw.get("credential_compromised"))

    if occurred is not None and not errors:
        deadline = occurred + timedelta(hours=24)
        if now > deadline:
            warnings.append({"field": "occurred_at", "code": "window_passed", "message": "The 24-hour window has already passed. File anyway — you can still report."})

    details = {
        "incident_type": itype_clean,
        "amount": amount if amount is not None else 0,
        "occurred_at": iso_utc(occurred) if occurred else None,
        "utr": utr,
        "payee": payee,
        "bank": bank,
        "suspects": suspects,
        "channel": channel,
        "credential_compromised": cred,
    }
    return details, errors, warnings


# ---------------------------------------------------------------------------
# Extraction result parsing (LLM output -> strict draft, never trusted)
# ---------------------------------------------------------------------------

def _empty_extraction() -> dict[str, Any]:
    return {
        "incident_type": None,
        "amount": None,
        "occurred_at": None,
        "utr": None,
        "payee": None,
        "bank": None,
        "suspects": [],
        "channel": None,
        "credential_compromised": None,
        "evidence_notes": None,
    }


_ITYPE_MAP = {
    "upi": "upi", "upi transfer": "upi", "upi id": "upi", "upi payment": "upi",
    "bank_transfer": "bank_transfer", "bank transfer": "bank_transfer", "neft": "bank_transfer",
    "imps": "bank_transfer", "rtgs": "bank_transfer", "net banking": "bank_transfer",
    "card": "card", "card transaction": "card", "debit card": "card", "credit card": "card",
    "other": "other",
}
_CHANNEL_MAP = {
    "call": "call", "phone call": "call", "video call": "call", "phone": "call", "voice call": "call",
    "whatsapp": "whatsapp", "whatsapp chat": "whatsapp",
    "sms": "sms", "text message": "sms", "text": "sms", "message": "sms",
    "app": "app", "website": "app", "web": "app",
    "link": "link", "url": "link",
    "other": "other",
}


def _to_bool_or_none(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "y", "1"):
            return True
        if s in ("false", "no", "n", "0"):
            return False
    return None


def parse_extraction(raw_text: str, now: datetime | None = None) -> dict[str, Any]:
    """Turn model text into a validated extraction draft.

    Anything missing, malformed or out of range becomes None (the UI shows
    "Not found — please check"). Never raises on bad model output.
    """
    now = to_utc(now or now_utc())
    fields = _empty_extraction()
    if not isinstance(raw_text, str) or not raw_text.strip():
        return {"fields": fields, "recognized": [], "parsed": False}

    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    data: Any = None
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
        except (ValueError, TypeError):
            data = None
    if not isinstance(data, dict):
        return {"fields": fields, "recognized": [], "parsed": False}

    # incident_type
    it = data.get("incident_type")
    if isinstance(it, str):
        fields["incident_type"] = _ITYPE_MAP.get(it.strip().lower())

    # amount
    amount = _as_int_money(data.get("amount"))
    if amount is not None and 0 < amount <= MAX_AMOUNT:
        fields["amount"] = amount

    # occurred_at
    occurred = parse_iso(data.get("occurred_at"))
    if occurred is not None and occurred <= now + timedelta(minutes=15) and occurred >= now - timedelta(days=3650):
        fields["occurred_at"] = iso_utc(occurred)

    # utr
    utr = data.get("utr")
    if utr is not None:
        cand = re.sub(r"[\s\-]", "", str(utr)).upper()
        if re.fullmatch(r"[A-Z0-9]{6,30}", cand) and any(ch.isdigit() for ch in cand):
            fields["utr"] = cand

    # payee
    payee = data.get("payee")
    if isinstance(payee, str) and payee.strip() and payee.strip().lower() not in ("null", "none", "unknown", "n/a"):
        fields["payee"] = mask_sensitive(re.sub(r"\s+", " ", payee).strip())[:120].strip() or None

    # bank
    bank = data.get("bank")
    if isinstance(bank, str) and bank.strip() and bank.strip().lower() not in ("null", "none", "unknown", "n/a"):
        fields["bank"] = re.sub(r"\s+", " ", bank).strip()[:80] or None

    # suspects (the prompt asks for a JSON list; anything else is treated as missing)
    raw_suspects = data.get("suspects")
    if isinstance(raw_suspects, list):
        cleaned: list[str] = []
        seen: set[str] = set()
        for s in raw_suspects:
            if isinstance(s, (str, int, float)):
                v = mask_sensitive(re.sub(r"\s+", " ", str(s)).strip())[:120].strip()
                if v and v.lower() not in seen and v.lower() not in ("null", "none", "unknown", "n/a"):
                    seen.add(v.lower())
                    cleaned.append(v)
            if len(cleaned) >= MAX_SUSPECTS:
                break
        fields["suspects"] = cleaned

    # channel
    ch = data.get("channel")
    if isinstance(ch, str):
        fields["channel"] = _CHANNEL_MAP.get(ch.strip().lower())

    # credential_compromised
    fields["credential_compromised"] = _to_bool_or_none(data.get("credential_compromised"))

    # evidence_notes
    notes = data.get("evidence_notes")
    if isinstance(notes, str) and notes.strip() and notes.strip().lower() not in ("null", "none", "unknown", "n/a"):
        fields["evidence_notes"] = mask_sensitive(re.sub(r"\s+", " ", notes).strip())[:300]

    recognized = [
        k for k in ("incident_type", "amount", "occurred_at", "utr", "payee", "bank", "suspects", "channel", "credential_compromised")
        if fields.get(k) not in (None, "", [])
    ]
    return {"fields": fields, "recognized": recognized, "parsed": True}


# ---------------------------------------------------------------------------
# Playbook: the deterministic first-24-hours plan
# ---------------------------------------------------------------------------

def _step_library() -> dict[str, dict[str, Any]]:
    return {
        "block_card": {
            "id": "block_card",
            "phase": "now",
            "milestone": False,
            "source": "rbi_2017",
            "title": {
                "en": "Block your card or reset your credentials",
                "hi": "कार्ड ब्लॉक करें या पिन/पासवर्ड बदलें",
            },
            "summary": {
                "en": "If your card was used, or you shared an OTP, PIN, CVV or password — stop any further loss first.",
                "hi": "अगर आपका कार्ड इस्तेमाल हुआ है, या आपने OTP, PIN, CVV या पासवर्ड शेयर किया है — तो पहले आगे का नुकसान रोकें।",
            },
            "actions": {
                "en": [
                    "Open your bank app → Cards → Block card (or use the freeze option).",
                    "If you shared your UPI PIN or password, change it in the app right now.",
                    "Never share the new OTP or PIN with anyone — not even someone claiming to be from the bank.",
                ],
                "hi": [
                    "बैंक ऐप खोलें → Cards → Block card (या freeze विकल्प चुनें)।",
                    "अगर आपने UPI पिन या पासवर्ड शेयर किया है, तो अभी ऐप में बदल दें।",
                    "नया OTP या पिन किसी को न बताएं — बैंक बताकर कॉल करने वाले को भी नहीं।",
                ],
            },
            "done_label": {"en": "Card blocked / PIN changed", "hi": "कार्ड ब्लॉक / पिन बदल गया"},
            "note_prompt": {"en": "Note (optional)", "hi": "नोट (वैकल्पिक)"},
            "note_placeholder": {"en": "e.g. card blocked at 3:25 PM", "hi": "जैसे: 3:25 बजे कार्ड ब्लॉक किया"},
        },
        "call_1930": {
            "id": "call_1930",
            "phase": "now",
            "milestone": True,
            "source": "i4c_faq",
            "title": {
                "en": "Call 1930 — National Cyber Crime Helpline",
                "hi": "1930 पर कॉल करें — राष्ट्रीय साइबर अपराध हेल्पलाइन",
            },
            "summary": {
                "en": "Report the fraud now. The helpline can alert banks and payment services to try to stop or hold the money.",
                "hi": "अभी फ्रॉड की रिपोर्ट करें। हेल्पलाइन बैंकों और पेमेंट सेवाओं को सूचना देकर पैसा रोकने की कोशिश कर सकती है।",
            },
            "actions": {
                "en": [
                    "Keep your case open — read out the facts from “What to tell 1930” below.",
                    "Tell the officer what happened and the amount.",
                    "Note the acknowledgement number you receive by SMS. You will need it on cybercrime.gov.in.",
                ],
                "hi": [
                    "यह केस खुला रखें — नीचे दी “1930 पर क्या बताएं” लिस्ट पढ़कर सुनाएं।",
                    "अधिकारी को बताएं कि क्या हुआ और कितने पैसे गए।",
                    "SMS में आने वाला acknowledgement नंबर लिख लें। cybercrime.gov.in पर इसी की ज़रूरत होगी।",
                ],
            },
            "cta": {"label": {"en": "Call 1930", "hi": "1930 पर कॉल करें"}, "href": "tel:1930"},
            "done_label": {"en": "1930 called", "hi": "1930 पर कॉल हो गया"},
            "note_prompt": {
                "en": "Acknowledgement number from the SMS (optional if it hasn’t arrived yet)",
                "hi": "SMS में आया acknowledgement नंबर (अभी न मिला हो तो खाली छोड़ें)",
            },
            "note_placeholder": {"en": "e.g. 123456789012", "hi": "जैसे: 123456789012"},
        },
        "bank_report": {
            "id": "bank_report",
            "phase": "now",
            "milestone": False,
            "source": "rbi_2017",
            "title": {
                "en": "Report it to your bank and ask them to hold the transfer",
                "hi": "बैंक को सूचना दें और ट्रांसफर रोकने को कहें",
            },
            "summary": {
                "en": "Call your bank’s fraud line — the number on the back of your card or in the bank app — or visit the branch. Ask for a written complaint reference number.",
                "hi": "बैंक की फ्रॉड हेल्पलाइन पर कॉल करें (नंबर कार्ड के पीछे या बैंक ऐप में है) या शाखा जाएं। लिखित शिकायत का reference नंबर ज़रूर लें।",
            },
            "actions": {
                "en": [
                    "Say clearly: “This was a fraudulent transaction. I want it reported and the beneficiary account blocked.”",
                    "Ask for the complaint or reference number and note it below.",
                    "RBI rules ask customers to report unauthorised electronic transactions to the bank early — do this today, don’t wait.",
                ],
                "hi": [
                    "साफ़ शब्दों में कहें: “यह एक धोखाधड़ी वाला ट्रांज़ैक्शन है। मैं इसकी शिकायत दर्ज करवाना चाहता/चाहती हूं और beneficiary अकाउंट ब्लॉक करवाना चाहता/चाहती हूं।”",
                    "शिकायत या reference नंबर मांगें और नीचे नोट करें।",
                    "RBI के नियमों के मुताबिक अनधिकृत इलेक्ट्रॉनिक ट्रांज़ैक्शन की सूचना बैंक को जल्दी देनी चाहिए — यह काम आज ही करें, टालें नहीं।",
                ],
            },
            "done_label": {"en": "Bank informed", "hi": "बैंक को बता दिया"},
            "note_prompt": {"en": "Bank complaint / reference number (optional)", "hi": "बैंक शिकायत / reference नंबर (वैकल्पिक)"},
            "note_placeholder": {"en": "e.g. SR-8891204", "hi": "जैसे: SR-8891204"},
        },
        "portal_complaint": {
            "id": "portal_complaint",
            "phase": "within_24h",
            "milestone": True,
            "source": "i4c_faq",
            "title": {
                "en": "Complete the complaint on cybercrime.gov.in within 24 hours",
                "hi": "24 घंटे के अंदर cybercrime.gov.in पर शिकायत पूरी करें",
            },
            "summary": {
                "en": "Calling 1930 is only the first step. Use your acknowledgement number to finish the complaint on the National Cyber Crime Reporting Portal before the 24-hour window closes.",
                "hi": "सिर्फ़ 1930 पर कॉल करना काफ़ी नहीं है। acknowledgement नंबर से 24 घंटे के अंदर राष्ट्रीय साइबर अपराध रिपोर्टिंग पोर्टल पर शिकायत पूरी करें।",
            },
            "actions": {
                "en": [
                    "Open cybercrime.gov.in and choose the financial fraud / cyber financial fraud reporting option.",
                    "Enter your acknowledgement number and paste the complaint text from your pack.",
                    "Save the portal acknowledgement or complaint number you get at the end.",
                ],
                "hi": [
                    "cybercrime.gov.in खोलें और financial fraud / cyber financial fraud रिपोर्टिंग विकल्प चुनें।",
                    "अपना acknowledgement नंबर डालें और अपने pack से complaint टेक्स्ट पेस्ट करें।",
                    "आख़िर में मिलने वाला पोर्टल acknowledgement या complaint नंबर संभाल कर रखें।",
                ],
            },
            "cta": {"label": {"en": "Open cybercrime.gov.in", "hi": "cybercrime.gov.in खोलें"}, "href": "https://www.cybercrime.gov.in/"},
            "done_label": {"en": "Complaint filed on portal", "hi": "पोर्टल पर शिकायत दर्ज हो गई"},
            "note_prompt": {"en": "Portal acknowledgement / complaint number (optional)", "hi": "पोर्टल acknowledgement / complaint नंबर (वैकल्पिक)"},
            "note_placeholder": {"en": "e.g. 987654321", "hi": "जैसे: 987654321"},
        },
        "preserve_evidence": {
            "id": "preserve_evidence",
            "phase": "always",
            "milestone": False,
            "source": None,
            "title": {"en": "Keep the evidence safe", "hi": "सबूत संभाल कर रखें"},
            "summary": {
                "en": "Don’t delete chats, SMS, call logs or screenshots. They are what the complaint is built on.",
                "hi": "चैट, SMS, कॉल लॉग या स्क्रीनशॉट मिटाएं नहीं। शिकायत इन्हीं पर आधारित होती है।",
            },
            "actions": {
                "en": [
                    "Keep the chat, call log, SMS and payment screenshots on the phone.",
                    "Don’t reset the phone or uninstall the app that was involved.",
                    "Write down the suspect’s phone numbers, UPI IDs and links exactly as they appear.",
                ],
                "hi": [
                    "चैट, कॉल लॉग, SMS और पेमेंट स्क्रीनशॉट फ़ोन में रहने दें।",
                    "फ़ोन रीसेट न करें और जिस ऐप से जुड़ी घटना है उसे अनइंस्टॉल न करें।",
                    "संदिग्ध के फ़ोन नंबर, UPI ID और लिंक जैसे हैं वैसे ही लिख लें।",
                ],
            },
            "done_label": {"en": "Evidence saved", "hi": "सबूत संभाल लिए"},
        },
        "beware_recovery": {
            "id": "beware_recovery",
            "phase": "always",
            "milestone": False,
            "source": None,
            "title": {
                "en": "Don’t pay anyone who promises to “recover” your money",
                "hi": "पैसा “वापस दिलाने” का वादा करने वाले को पैसे न दें",
            },
            "summary": {
                "en": "No legitimate agency or agent asks for a fee, OTP or “security deposit” to recover fraud money. That is a second scam.",
                "hi": "फ्रॉड के पैसे वापस दिलाने के नाम पर कोई असली एजेंसी या एजेंट फीस, OTP या “security deposit” नहीं मांगती। वह दूसरा स्कैम है।",
            },
            "actions": {
                "en": [
                    "Don’t pay “recovery agents”, advocates or cyber experts who approach you first.",
                    "Official follow-up comes only through 1930, cybercrime.gov.in or your bank.",
                ],
                "hi": [
                    "खुद से संपर्क करने वाले “recovery agent”, वकील या साइबर एक्सपर्ट को पैसे न दें।",
                    "असली फॉलो-अप सिर्फ़ 1930, cybercrime.gov.in या आपके बैंक की तरफ़ से आता है।",
                ],
            },
            "done_label": {"en": "I understand", "hi": "मैं समझ गया / गई"},
        },
    }


STEP_ORDER = ("block_card", "call_1930", "bank_report", "portal_complaint", "preserve_evidence", "beware_recovery")
MILESTONE_STEPS = ("call_1930", "portal_complaint")


def build_playbook(details: dict[str, Any]) -> list[dict[str, Any]]:
    """Ordered, bilingual checklist for this incident. Pure function of confirmed details."""
    lib = _step_library()
    ids: list[str] = []
    if details.get("incident_type") == "card" or details.get("credential_compromised"):
        ids.append("block_card")
    ids.extend(["call_1930", "bank_report", "portal_complaint", "preserve_evidence", "beware_recovery"])
    steps: list[dict[str, Any]] = []
    for i, sid in enumerate(ids, start=1):
        step = json.loads(json.dumps(lib[sid]))  # deep copy so callers can't mutate library
        step["order"] = i
        steps.append(step)
    return steps


def initial_steps_state(steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {s["id"]: {"done": False, "doneAt": None, "note": None} for s in steps}


def merge_steps(steps: list[dict[str, Any]], state: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in steps:
        st = (state or {}).get(s["id"]) or {}
        merged = dict(s)
        merged["done"] = bool(st.get("done"))
        merged["doneAt"] = st.get("doneAt")
        merged["note"] = st.get("note")
        out.append(merged)
    return out


def next_step_id(merged_steps: list[dict[str, Any]]) -> str | None:
    for s in merged_steps:
        if not s.get("done"):
            return s["id"]
    return None


def case_status(merged_steps: list[dict[str, Any]]) -> str:
    return "complete" if all(s.get("done") for s in merged_steps) and merged_steps else "active"


def apply_step_toggle(
    steps_state: dict[str, dict[str, Any]],
    steps_meta: list[dict[str, Any]],
    step_id: str,
    done: bool,
    note: Any,
    now: datetime,
) -> dict[str, dict[str, Any]]:
    """Return updated per-step state. Raises KeyError for unknown step ids."""
    valid = {s["id"] for s in steps_meta}
    if step_id not in valid:
        raise KeyError(step_id)
    state = json.loads(json.dumps(steps_state or {}))
    for s in steps_meta:
        state.setdefault(s["id"], {"done": False, "doneAt": None, "note": None})
    cur = state[step_id]
    if done:
        cur["done"] = True
        cur["doneAt"] = cur.get("doneAt") or iso_utc(now)
        if note is not None:
            cleaned = clean_note(note)
            if cleaned is not None:
                cur["note"] = cleaned
    else:
        cur["done"] = False
        cur["doneAt"] = None
        # keep a previously entered note: users often un-tick by accident and re-tick
    return state


# ---------------------------------------------------------------------------
# Deadlines, urgency
# ---------------------------------------------------------------------------

def deadline_for(details: dict[str, Any]) -> datetime:
    occurred = parse_iso(details.get("occurred_at")) or now_utc()
    return occurred + timedelta(hours=24)


def urgency_for(now: datetime, deadline: datetime) -> dict[str, Any]:
    now = to_utc(now)
    remaining = int((to_utc(deadline) - now).total_seconds())
    if remaining <= 0:
        level = "expired"
    elif remaining <= 6 * 3600:
        level = "critical"
    elif remaining <= 12 * 3600:
        level = "soon"
    else:
        level = "open"
    return {"level": level, "remainingSeconds": remaining}


# ---------------------------------------------------------------------------
# Complaint pack: narrative, 1930 script, timeline
# ---------------------------------------------------------------------------

_TYPE_PHRASE = {
    "upi": "a UPI transfer",
    "bank_transfer": "a bank transfer (NEFT / IMPS / RTGS)",
    "card": "a card transaction",
    "other": "a transfer",
}

_CHANNEL_PHRASE = {
    "call": "a phone call",
    "whatsapp": "WhatsApp",
    "sms": "an SMS",
    "app": "an app or website",
    "link": "a link",
    "other": "another channel",
}


def _channel_sentence(details: dict[str, Any]) -> str:
    suspects = details.get("suspects") or []
    who = ", ".join(suspects)
    channel = details.get("channel")
    ch_phrase = _CHANNEL_PHRASE.get(channel or "")
    if ch_phrase and who:
        return f"Before the payment, I was contacted through {ch_phrase} from {who} and was deceived."
    if ch_phrase:
        return f"Before the payment, I was contacted through {ch_phrase} and was deceived."
    if who:
        return f"The payment was made after I was contacted at {who} and was deceived."
    return "I was deceived into making this payment."


def build_narrative(details: dict[str, Any], steps_state: dict[str, Any] | None = None) -> str:
    """First-person complaint paragraph using only confirmed facts."""
    state = steps_state or {}
    occurred = parse_iso(details.get("occurred_at")) or now_utc()
    when = format_ist(occurred)
    amount = format_inr(details.get("amount") or 0)
    itype = details.get("incident_type") or "other"
    payee = details.get("payee")
    utr = details.get("utr")
    bank = details.get("bank")

    if itype == "card":
        first = f"On {when}, a card transaction of Rs {amount} was made"
        if payee:
            first += f" at {payee}"
        if bank:
            first += f" on my {bank} card"
        first += ", which I did not authorise."
    else:
        phrase = _TYPE_PHRASE.get(itype, "a transfer")
        first = f"On {when}, I made {phrase} of Rs {amount}"
        if payee:
            first += f" to {payee}"
        if utr:
            first += f" (UTR / reference: {utr})"
        if bank:
            first += f" from my {bank} account"
        first += "."

    parts = [first]
    if details.get("credential_compromised"):
        parts.append("I had shared a confidential credential (such as an OTP, PIN or password) with the fraudster.")
    parts.append(_channel_sentence(details))

    call = state.get("call_1930") or {}
    ack = call.get("note")
    if call.get("done"):
        if ack:
            parts.append(f"I reported the fraud on the National Cyber Crime Helpline (1930) and received acknowledgement number {ack}.")
        else:
            parts.append("I reported the fraud on the National Cyber Crime Helpline (1930).")
    else:
        parts.append("I am reporting the fraud on the National Cyber Crime Helpline (1930) and completing this complaint on the National Cyber Crime Reporting Portal within 24 hours, as instructed.")

    bank_rec = state.get("bank_report") or {}
    if bank_rec.get("done"):
        if bank_rec.get("note"):
            parts.append(f"I have also informed my bank, which gave me complaint / reference number {bank_rec['note']}.")
        else:
            parts.append("I have also informed my bank about the fraudulent transaction.")
    else:
        parts.append("I am informing my bank to report the fraudulent transaction and to request that the transfer be held or reversed.")

    parts.append("I request that the beneficiary account or wallet be frozen and the amount be traced. I have preserved all chats, call records, SMS and screenshots as evidence.")
    return " ".join(parts)


def build_pack(details: dict[str, Any], steps: list[dict[str, Any]], steps_state: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any]:
    """Everything the user can copy, read aloud on 1930, print or email."""
    now = to_utc(now or now_utc())
    state = steps_state or {}
    occurred = parse_iso(details.get("occurred_at")) or now
    deadline = occurred + timedelta(hours=24)
    amount_txt = f"₹{format_inr(details.get('amount') or 0)}"
    suspects = details.get("suspects") or []
    channel = details.get("channel")

    facts: list[dict[str, str]] = [
        {"label": "Amount", "value": amount_txt},
        {"label": "Date and time", "value": f"{format_ist_date(occurred)} at {format_ist_time(occurred)} IST"},
        {"label": "Type", "value": INCIDENT_TYPE_LABELS.get(details.get("incident_type") or "other", INCIDENT_TYPE_LABELS["other"])["en"].replace(" (NEFT / IMPS / RTGS)", "")},
    ]
    if details.get("utr"):
        facts.append({"label": "UTR / reference", "value": details["utr"]})
    if details.get("payee"):
        facts.append({"label": "Paid to", "value": details["payee"]})
    if details.get("bank"):
        facts.append({"label": "Bank", "value": details["bank"]})
    if suspects:
        facts.append({"label": "Suspect contacts", "value": ", ".join(suspects)})
    if channel:
        facts.append({"label": "Reached you via", "value": CHANNEL_LABELS.get(channel, CHANNEL_LABELS["other"])["en"]})
    facts.append({"label": "Credential shared", "value": "Yes" if details.get("credential_compromised") else "No"})

    tell_1930 = [
        f"I am reporting a cyber fraud that happened on {format_ist_date(occurred)} at {format_ist_time(occurred)} IST.",
        f"Amount: {amount_txt}",
        f"Type: {_TYPE_PHRASE.get(details.get('incident_type') or 'other', 'a transfer')}",
    ]
    if details.get("utr"):
        tell_1930.append(f"UTR / reference: {details['utr']}")
    if details.get("payee"):
        tell_1930.append(f"Paid to: {details['payee']}")
    if details.get("bank"):
        tell_1930.append(f"From: {details['bank']} account")
    if suspects:
        tell_1930.append(f"Suspect contact: {', '.join(suspects)}")
    if channel:
        tell_1930.append(f"Reached me through: {CHANNEL_LABELS.get(channel, CHANNEL_LABELS['other'])['en']}")
    tell_1930.append("Please tell me the acknowledgement number I should use on cybercrime.gov.in.")

    narrative = build_narrative(details, state)

    timeline = [
        {"at": format_ist_time(occurred), "label": f"Money left the account — {amount_txt}"},
    ]
    for s in steps:
        if s.get("id") in ("call_1930", "portal_complaint", "bank_report") and s.get("done"):
            st = state.get(s["id"]) or {}
            done_at = parse_iso(st.get("doneAt"))
            entry = {"at": format_ist_time(done_at) if done_at else "", "label": s["title"]["en"] + (f" — {st.get('note')}" if st.get("note") else "")}
            timeline.append(entry)
    timeline.append({"at": format_ist_time(deadline), "label": "24-hour window closes"})

    return {
        "generatedAt": iso_utc(now),
        "facts": facts,
        "tell1930": tell_1930,
        "narrative": narrative,
        "timeline": timeline,
        "evidenceChecklist": [
            "SMS alerts from the bank (payment and OTP messages)",
            "UPI or payment app transaction screenshot with UTR",
            "Chat screenshots (WhatsApp / SMS / app) with the suspect",
            "Call log or video-call history from the suspect’s number",
            "The link or QR code the suspect sent",
        ],
        "sources": SOURCES,
    }


# ---------------------------------------------------------------------------
# Voice (Polly) scripts
# ---------------------------------------------------------------------------

def speak_text(step_id: str | None, lang: str, details: dict[str, Any], status: str = "active") -> str:
    lang = "hi" if lang == "hi" else "en"
    if status == "complete" or step_id is None:
        if lang == "hi":
            return "आपके सभी कदम पूरे हैं। शिकायत का नंबर संभाल कर रखें और बैंक के जवाब का इंतज़ार करें।"
        return "All your steps are done. Keep your complaint numbers safe and follow up with your bank."

    amount = format_inr(details.get("amount") or 0)
    occurred = parse_iso(details.get("occurred_at")) or now_utc()
    date_en = format_ist_date(occurred, "en")
    date_hi = format_ist_date(occurred, "hi")

    if lang == "hi":
        table = {
            "block_card": "अगला कदम: अपना कार्ड ब्लॉक करें और पिन या पासवर्ड बदलें। बैंक ऐप खोलें, कार्ड्स में जाकर कार्ड ब्लॉक करें। नया ओटीपी या पिन किसी को न बताएं।",
            "call_1930": f"अगला कदम: 1930 पर कॉल करें। राष्ट्रीय साइबर अपराध हेल्पलाइन। बताएं कि {date_hi} को {amount} रुपये का फ्रॉड हुआ। एसएमएस में आया acknowledgement नंबर लिख लें।",
            "bank_report": "अगला कदम: बैंक की फ्रॉड हेल्पलाइन पर कॉल करें और शिकायत दर्ज करें। लिखित शिकायत का रेफरेंस नंबर ज़रूर लें।",
            "portal_complaint": "अगला कदम: cybercrime डॉट gov डॉट in पर शिकायत पूरी करें। acknowledgement नंबर डालें और अपने complaint pack से टेक्स्ट पेस्ट करें। यह काम 24 घंटे के अंदर करना है।",
            "preserve_evidence": "अगला कदम: सबूत संभाल कर रखें। चैट, एसएमएस, कॉल लॉग और स्क्रीनशॉट मिटाएं नहीं। फोन रीसेट न करें।",
            "beware_recovery": "याद रखें: पैसा वापस दिलाने के नाम पर किसी को फीस, ओटीपी या सिक्योरिटी डिपॉजिट न दें।",
        }
        return table.get(step_id, "अगले कदम के लिए स्क्रीन पर दिए निर्देश पढ़ें।")
    table_en = {
        "block_card": "Next step: block your card and reset your credentials. Open your bank app, go to cards and block the card. Never share the new O T P or PIN with anyone.",
        "call_1930": f"Next step: call 1930, the National Cyber Crime Helpline. Tell them a fraud of {amount} rupees happened on {date_en}. Note the acknowledgement number they send by S M S.",
        "bank_report": "Next step: call your bank's fraud helpline and report the transaction. Ask for a written complaint reference number.",
        "portal_complaint": "Next step: complete your complaint on cybercrime dot gov dot in. Enter your acknowledgement number and paste the text from your complaint pack. This must be done within 24 hours.",
        "preserve_evidence": "Next step: keep the evidence safe. Do not delete chats, S M S, call logs or screenshots. Do not reset your phone.",
        "beware_recovery": "Remember: never pay a fee, O T P or security deposit to anyone promising to recover your money.",
    }
    return table_en.get(step_id, "Follow the instructions on screen for your next step.")


# ---------------------------------------------------------------------------
# Public case view
# ---------------------------------------------------------------------------

def _source_for(source_id: str | None) -> dict[str, str] | None:
    if not source_id:
        return None
    for s in SOURCES:
        if s["id"] == source_id:
            return {"short": s["short"], "url": s["url"]}
    return None


def build_public_case(item: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """The exact JSON the app sees for a case (no secrets, no task tokens)."""
    now = to_utc(now or now_utc())
    details = item.get("details") or {}
    steps = build_playbook(details)
    state = item.get("steps") or {}
    merged = merge_steps(steps, state)
    for s in merged:
        s["source"] = _source_for(s.get("source"))
    deadline = deadline_for(details)
    urg = urgency_for(now, deadline)
    nid = next_step_id(merged)
    status = case_status(merged)
    done_count = sum(1 for s in merged if s.get("done"))
    speaker = speak_text(nid, "en", details, status)
    return {
        "caseId": item.get("caseId"),
        "createdAt": item.get("createdAt"),
        "details": details,
        "steps": merged,
        "phaseLabels": PHASE_LABELS,
        "nextStepId": nid,
        "doneCount": done_count,
        "totalCount": len(merged),
        "status": status,
        "deadline": iso_utc(deadline),
        "serverNow": iso_utc(now),
        "urgency": urg["level"],
        "remainingSeconds": urg["remainingSeconds"],
        "emailSet": bool(item.get("email")),
        "workflowActive": bool(item.get("workflowActive")),
        "reminderPolicy": {
            "callEveryMinutes": int(item.get("waitSecondsCall") or 600) // 60,
            "portalEveryMinutes": int(item.get("waitSecondsPortal") or 3600) // 60,
        },
        "evidenceCount": len(item.get("evidenceKeys") or []),
        "voiceScript": speak_text(nid, "en", details, status),
        "pack": build_pack(details, merged, state, now),
        "sources": SOURCES,
        "isSample": bool(item.get("isSample")),
    }


# ---------------------------------------------------------------------------
# IDs, e-mail validation
# ---------------------------------------------------------------------------

_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_case_id() -> str:
    return "p24-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(10))


def new_token() -> str:
    return secrets.token_urlsafe(32)


_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def validate_email(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if len(s) > 254 or not _EMAIL_RE.match(s):
        return None
    return s.lower()
