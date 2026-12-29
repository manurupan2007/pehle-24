// API client, shared types, local case storage and AI key storage for Pehle 24.
// Stateless: the server has no database. Case state lives in localStorage and
// can travel in a share link's URL fragment (#s=...).

import type { Bi } from "./i18n";

export const API_BASE = (import.meta.env.VITE_API_BASE ?? "/api").replace(/\/+$/, "");

export type Capabilities = {
  extract: boolean;
  serverKey: boolean;
  clientKey: boolean;
  providers: string[];
  defaultProvider: "gemini" | "openai";
};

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
  headers?: Record<string, string>;
  body?: unknown;
  signal?: AbortSignal;
};

async function request<T>(path: string, opts: RequestOpts = {}): Promise<T> {
  const { method = "GET", headers: extraHeaders, body, signal } = opts;
  const headers: Record<string, string> = { ...(extraHeaders ?? {}) };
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
    request<ExtractResponse>("/extract", { method: "POST", headers: aiHeaders(), body: { images } }),
  createCase: (payload: { details: Record<string, unknown>; isSample?: boolean }) =>
    request<{ caseId: string; case: PublicCase; state: CaseState; warnings: FieldError[] }>("/cases", {
      method: "POST",
      body: { action: "create", ...payload },
    }),
  buildCase: (state: CaseState) =>
    request<{ case: PublicCase; state: CaseState; warnings: FieldError[] }>("/cases", {
      method: "POST",
      body: { action: "build", state },
    }),
  toggleStep: (state: CaseState, stepId: string, done: boolean, note?: string | null) =>
    request<{ case: PublicCase; state: CaseState; warnings: FieldError[] }>("/cases", {
      method: "POST",
      body: { action: "toggle", state, stepId, done, note: note ?? null },
    }),
};

// ---- AI key config (stored per browser; never sent anywhere but /api/extract)

export type AIProvider = "gemini" | "openai";
export type AIConfig = { provider: AIProvider; key: string; model: string; baseUrl: string };

const AI_STORAGE_KEY = "p24.ai";
const DEFAULT_AI: AIConfig = { provider: "gemini", key: "", model: "", baseUrl: "" };

export const GEMINI_KEY_URL = "https://aistudio.google.com/apikey";

export function getAIConfig(): AIConfig {
  try {
    const raw = localStorage.getItem(AI_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<AIConfig>;
      return {
        provider: parsed.provider === "openai" ? "openai" : "gemini",
        key: typeof parsed.key === "string" ? parsed.key : "",
        model: typeof parsed.model === "string" ? parsed.model : "",
        baseUrl: typeof parsed.baseUrl === "string" ? parsed.baseUrl : "",
      };
    }
  } catch {
    /* ignore */
  }
  return { ...DEFAULT_AI };
}

export function saveAIConfig(cfg: AIConfig): void {
  try {
    localStorage.setItem(AI_STORAGE_KEY, JSON.stringify(cfg));
  } catch {
    /* private mode etc. */
  }
}

export function aiHeaders(): Record<string, string> {
  const cfg = getAIConfig();
  const key = cfg.key.trim();
  if (!key) return {};
  const headers: Record<string, string> = { "X-AI-Provider": cfg.provider, "X-AI-Key": key };
  if (cfg.model.trim()) headers["X-AI-Model"] = cfg.model.trim();
  if (cfg.provider === "openai" && cfg.baseUrl.trim()) headers["X-AI-Base-Url"] = cfg.baseUrl.trim();
  return headers;
}

// ---- case state (stored per browser, optionally carried in a share link)

export type StepState = { done: boolean; doneAt: string | null; note: string | null };

export type CaseState = {
  caseId: string;
  createdAt: string;
  details: Details;
  steps: Record<string, StepState>;
  isSample: boolean;
};

const caseStorageKey = (caseId: string) => `p24.case.${caseId}`;

export function saveCaseState(state: CaseState): void {
  try {
    localStorage.setItem(caseStorageKey(state.caseId), JSON.stringify(state));
  } catch {
    /* private mode etc. */
  }
}

export function deleteCaseState(caseId: string): void {
  try {
    localStorage.removeItem(caseStorageKey(caseId));
  } catch {
    /* ignore */
  }
}

export function getCaseState(caseId: string): CaseState | null {
  try {
    const raw = localStorage.getItem(caseStorageKey(caseId));
    if (!raw) return null;
    return asCaseState(JSON.parse(raw));
  } catch {
    return null;
  }
}

function asCaseState(value: unknown): CaseState | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Record<string, unknown>;
  if (typeof v.caseId !== "string" || !v.caseId) return null;
  if (!v.details || typeof v.details !== "object") return null;
  if (!v.steps || typeof v.steps !== "object") return null;
  const d = v.details as Record<string, unknown>;
  if (typeof d.incident_type !== "string" || typeof d.amount !== "number" || typeof d.occurred_at !== "string") return null;
  const steps: Record<string, StepState> = {};
  for (const [k, raw] of Object.entries(v.steps as Record<string, unknown>)) {
    if (!raw || typeof raw !== "object") continue;
    const r = raw as Record<string, unknown>;
    steps[k] = {
      done: Boolean(r.done),
      doneAt: typeof r.doneAt === "string" ? r.doneAt : null,
      note: typeof r.note === "string" ? r.note : null,
    };
  }
  return {
    caseId: v.caseId,
    createdAt: typeof v.createdAt === "string" ? v.createdAt : new Date().toISOString(),
    details: d as unknown as Details,
    steps,
    isSample: Boolean(v.isSample),
  };
}

function bytesToBase64Url(bytes: Uint8Array): string {
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBytes(value: string): Uint8Array {
  const b64 = value.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (value.length % 4)) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
  return out;
}

export function encodeCaseState(state: CaseState): string {
  const json = JSON.stringify(state);
  return bytesToBase64Url(new TextEncoder().encode(json));
}

export function decodeCaseState(value: string): CaseState | null {
  try {
    const bytes = base64UrlToBytes(value);
    const parsed: unknown = JSON.parse(new TextDecoder().decode(bytes));
    return asCaseState(parsed);
  } catch {
    return null;
  }
}

/**
 * Resolve a case's state: first from a share link's URL fragment (#s=...), then
 * from localStorage. The fragment is stripped from the address bar and saved
 * locally so the link doesn't linger in history.
 */
export function resolveCaseState(caseId: string): CaseState | null {
  if (typeof window !== "undefined") {
    const raw = window.location.hash.replace(/^#/, "");
    if (raw) {
      const params = new URLSearchParams(raw);
      const s = params.get("s");
      if (s) {
        const decoded = decodeCaseState(s);
        try {
          const clean = `${window.location.pathname}${window.location.search}`;
          window.history.replaceState(null, "", clean);
        } catch {
          /* ignore */
        }
        if (decoded) {
          saveCaseState(decoded);
          return decoded;
        }
      }
    }
  }
  return getCaseState(caseId);
}
