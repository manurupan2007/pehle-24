import type { Lang } from "./i18n";

const IST_OFFSET_MS = 330 * 60 * 1000; // +05:30

const MONTHS_EN = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const MONTHS_HI = [
  "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
  "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
];

function istParts(iso: string): { y: number; mo: number; d: number; h: number; mi: number } | null {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return null;
  const t = new Date(ms + IST_OFFSET_MS);
  return {
    y: t.getUTCFullYear(),
    mo: t.getUTCMonth() + 1,
    d: t.getUTCDate(),
    h: t.getUTCHours(),
    mi: t.getUTCMinutes(),
  };
}

export function formatInr(amount: number): string {
  const n = Math.round(Math.abs(Number(amount) || 0));
  const s = String(n);
  if (s.length <= 3) return (amount < 0 ? "-" : "") + s;
  const last3 = s.slice(-3);
  let head = s.slice(0, -3);
  const parts: string[] = [];
  while (head.length > 2) {
    parts.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) parts.unshift(head);
  return (amount < 0 ? "-" : "") + parts.join(",") + "," + last3;
}

export function formatIstTime(iso: string): string {
  const p = istParts(iso);
  if (!p) return "";
  const hour = p.h % 12 || 12;
  const ampm = p.h < 12 ? "AM" : "PM";
  return `${hour}:${String(p.mi).padStart(2, "0")} ${ampm}`;
}

export function formatIstDate(iso: string, lang: Lang): string {
  const p = istParts(iso);
  if (!p) return "";
  const months = lang === "hi" ? MONTHS_HI : MONTHS_EN;
  return `${p.d} ${months[p.mo - 1]} ${p.y}`;
}

export function formatIst(iso: string, lang: Lang): string {
  const date = formatIstDate(iso, lang);
  const time = formatIstTime(iso);
  if (!date) return "";
  return lang === "hi" ? `${date} को ${time} बजे` : `${date} at ${time} IST`;
}

/** ISO string -> value for <input type="datetime-local"> in IST (YYYY-MM-DDTHH:mm). */
export function isoToIstInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const p = istParts(iso);
  if (!p) return "";
  return `${p.y}-${String(p.mo).padStart(2, "0")}-${String(p.d).padStart(2, "0")}T${String(p.h).padStart(2, "0")}:${String(p.mi).padStart(2, "0")}`;
}

/** Current time as an IST datetime-local value, rounded down to the minute. */
export function nowIstInput(): string {
  const t = new Date(Date.now() + IST_OFFSET_MS);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}T${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}`;
}

/** Seconds -> "HH:MM:SS" (absolute value; caller decides signs/labels). */
export function formatCountdown(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(Math.abs(totalSeconds)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(h)}:${pad(m)}:${pad(sec)}`;
}

/** Compact "3 h 40 min" / "3 घं 40 मि" for copy. */
export function formatLeft(seconds: number, lang: Lang): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (lang === "hi") {
    if (h > 0) return m > 0 ? `${h} घं ${m} मि` : `${h} घं`;
    if (m > 0) return `${m} मि`;
    return `${s} सेकंड`;
  }
  if (h > 0) return m > 0 ? `${h} h ${m} min` : `${h} h`;
  if (m > 0) return `${m} min`;
  return `${s} sec`;
}

export type Urgency = "open" | "soon" | "critical" | "expired";

export function urgencyFromSeconds(remaining: number): Urgency {
  if (remaining <= 0) return "expired";
  if (remaining <= 6 * 3600) return "critical";
  if (remaining <= 12 * 3600) return "soon";
  return "open";
}

/** Parse a datetime-local value (read as IST wall-clock) to a JS timestamp, for previews. */
export function istInputToMs(value: string): number | null {
  if (!value) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!m) return null;
  return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) - IST_OFFSET_MS;
}
