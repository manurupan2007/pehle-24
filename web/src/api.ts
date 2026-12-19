// API client + shared types for the Pehle 24 backend.
// Dev: API_BASE = "/api" (Vite proxy -> local_server.py on :8787).
// Prod: VITE_API_BASE = Lambda Function URL.

import type { Bi } from "./i18n";

export const API_BASE = (import.meta.env.VITE_API_BASE ?? "/api").replace(/\/+$/, "");

export type Capabilities = { extract: boolean; email: boolean; voice: boolean; workflow: boolean };
export type Health = {
  ok: boolean;
  service: string;
  version: string;
  time: string;
  capabilities: Capabilities;
};

export type IncidentType = "upi" | "bank_transfer" | "card" | "other";
export type Channel = "call" | "whatsapp" | "sms" | "app" | "link" | "other";
export type Phase = "now" | "within_24h" | "always";

export type Details = {
  incident_type: IncidentType;
  amount: number;
  occurred_at: string;
  utr: string | null;
  payee: string | null;
  bank: string | null;
  suspects: string[];
  channel: Channel | null;
  credential_compromised: boolean;
};

export type StepSource = { short: string; url: string };

export type Step = {
  id: string;
  phase: Phase;
  milestone: boolean;
  source: StepSource | null;
  order: number;
  title: Bi;
  summary: Bi;
  actions: { en: string[]; hi: string[] };
  cta?: { label: Bi; href: string };
  done_label: Bi;
  note_prompt?: Bi;
  note_placeholder?: Bi;
  done: boolean;
  doneAt: string | null;
  note: string | null;
};

export type PackFact = { label: string; value: string };
export type PackTimelineEntry = { at: string; label: string };

export type OfficialSource = { id: string; short: string; label: string; url: string };

export type Pack = {
  generatedAt: string;
  facts: PackFact[];
  tell1930: string[];
  narrative: string;
  timeline: PackTimelineEntry[];
  evidenceChecklist: string[];
  sources: OfficialSource[];
};

export type PublicCase = {
  caseId: string;
  createdAt: string;
  details: Details;
  steps: Step[];
  phaseLabels: Record<Phase, Bi>;
  nextStepId: string | null;
  doneCount: number;
  totalCount: number;
  status: "active" | "complete";
  deadline: string;
  serverNow: string;
  urgency: "open" | "soon" | "critical" | "expired";
  remainingSeconds: number;
  emailSet: boolean;
  workflowActive: boolean;
  reminderPolicy: { callEveryMinutes: number; portalEveryMinutes: number };
  evidenceCount: number;
  voiceScript: string;
  pack: Pack;
  sources: OfficialSource[];
  isSample: boolean;
};

export type ExtractionFields = {
  incident_type: IncidentType | null;
  amount: number | null;
  occurred_at: string | null;
  utr: string | null;
  payee: string | null;
  bank: string | null;
  suspects: string[];
  channel: Channel | null;
  credential_compromised: boolean | null;
  evidence_notes: string | null;
};

export type ExtractResponse = {
  ok: boolean;
  fields: ExtractionFields | null;
  recognized: string[];
  model: string | null;
  ms?: number;
  error?: string;
  message?: string;
};

export type ImagePayload = { mediaType: string; dataBase64: string };

export type FieldError = { field: string; code: string; message: string };

export class ApiError extends Error {
  status: number;
  code: string;
  data: Record<string, unknown>;
  constructor(status: number, code: string, message: string, data: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

type RequestOpts = {
  method?: string;
  token?: string;
  body?: unknown;
  signal?: AbortSignal;
};

async function request<T>(path: string, opts: RequestOpts = {}): Promise<T> {
  const { method = "GET", token, body, signal } = opts;
  const headers: Record<string, string> = {};
  if (token) headers["X-Case-Token"] = token;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (e) {
    if ((e as Error)?.name === "AbortError") throw e;
    throw new ApiError(0, "network", "Network request failed");
  }

  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const d = (data && typeof data === "object" ? data : {}) as Record<string, unknown>;
    const code = typeof d.error === "string" ? d.error : `http_${res.status}`;
    const message = typeof d.message === "string" ? d.message : `Request failed (${res.status})`;
    throw new ApiError(res.status, code, message, d);
  }
  return data as T;
}

export const api = {
  health: () => request<Health>("/health"),
  extract: (images: ImagePayload[]) =>
    request<ExtractResponse>("/extract", { method: "POST", body: { images } }),
  createCase: (payload: {
    details: Record<string, unknown>;
    email?: string;
    images?: ImagePayload[];
    modelUsed?: string;
    isSample?: boolean;
  }) => request<{ caseId: string; token: string; case: PublicCase; warnings: FieldError[] }>("/cases", {
    method: "POST",
    body: payload,
  }),
  getCase: (caseId: string, token: string) =>
    request<{ case: PublicCase }>(`/cases/${encodeURIComponent(caseId)}`, { token }),
  toggleStep: (caseId: string, token: string, stepId: string, done: boolean, note?: string | null) =>
    request<{ case: PublicCase }>(
      `/cases/${encodeURIComponent(caseId)}/steps/${encodeURIComponent(stepId)}`,
      { method: "POST", token, body: { done, note: note ?? null } }
    ),
  emailPack: (caseId: string, token: string) =>
    request<{ ok: boolean; sentTo: string }>(`/cases/${encodeURIComponent(caseId)}/email-pack`, {
      method: "POST",
      token,
      body: {},
    }),
  voice: (caseId: string, token: string, lang: "en" | "hi") =>
    request<{ ok: boolean; lang: string; text: string; contentType: string; audioBase64: string }>(
      `/cases/${encodeURIComponent(caseId)}/voice`,
      { method: "POST", token, body: { lang } }
    ),
  deleteCase: (caseId: string, token: string) =>
    request<{ ok: boolean }>(`/cases/${encodeURIComponent(caseId)}`, { method: "DELETE", token }),
};

// ---- case tokens (stored per device; also accepted as /case/:id#t=...) -------

const tokenKey = (caseId: string) => `p24.tok.${caseId}`;

export function saveToken(caseId: string, token: string): void {
  try {
    localStorage.setItem(tokenKey(caseId), token);
  } catch {
    /* private mode etc. */
  }
}

export function forgetToken(caseId: string): void {
  try {
    localStorage.removeItem(tokenKey(caseId));
  } catch {
    /* ignore */
  }
}

/**
 * Read the case token from the URL fragment (#t=...) or localStorage.
 * A token found in the URL is NOT persisted here — the page saves it only after
 * the server accepts it (so a bad link never overwrites a good saved token).
 * The fragment is stripped from the address bar either way.
 */
export function resolveToken(caseId: string): string | null {
  let fromHash: string | null = null;
  if (typeof window !== "undefined") {
    const raw = window.location.hash.replace(/^#/, "");
    if (raw) {
      const params = new URLSearchParams(raw);
      const t = params.get("t");
      if (t) fromHash = t;
    }
  }
  if (fromHash) {
    // Strip the token from the address bar so it doesn't linger in history/screenshots.
    try {
      const clean = `${window.location.pathname}${window.location.search}`;
      window.history.replaceState(null, "", clean);
    } catch {
      /* ignore */
    }
    return fromHash;
  }
  try {
    return localStorage.getItem(tokenKey(caseId));
  } catch {
    return null;
  }
}
