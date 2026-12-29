import { useEffect, useRef, useState, type ChangeEvent, type DragEvent, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  ApiError,
  GEMINI_KEY_URL,
  api,
  getAIConfig,
  saveAIConfig,
  saveCaseState,
  type AIConfig,
  type AIProvider,
  type Channel,
  type ExtractionFields,
  type IncidentType,
} from "../api";
import { useHealth } from "../health";
import { useLang, type StringKey } from "../i18n";
import {
  formatInr,
  isoToIstInput,
  istInputToMs,
  nowIstInput,
} from "../format";
import {
  Alert,
  ArrowLeft,
  ArrowRight,
  Camera,
  Check,
  Plus,
  Sparkle,
  Trash,
  X,
} from "../components/Icons";

type Uploaded = {
  id: string;
  name: string;
  dataUrl: string;
  base64: string;
  mediaType: string;
};

type SampleExpected = {
  files: string[];
  label: string;
  expected: Record<string, unknown>;
};
type SampleMap = Record<string, SampleExpected>;

type Cred = "yes" | "no" | "unsure";
type FormState = {
  incident_type: IncidentType | "";
  amount: string;
  occurred_at: string;
  utr: string;
  payee: string;
  bank: string;
  suspects: string[];
  channel: Channel | "";
  cred: Cred;
};

const EMPTY_FIELDS: ExtractionFields = {
  incident_type: null,
  amount: null,
  occurred_at: null,
  utr: null,
  payee: null,
  bank: null,
  suspects: [],
  channel: null,
  credential_compromised: null,
  evidence_notes: null,
};

const AMOUNT_LIMIT = 10_000_000_000n; // ₹1,000 crore, same as server MAX_AMOUNT

function parseAmount(value: string): number | null {
  const cleaned = value.replace(/[₹,\s]/g, "");
  if (!cleaned || !/^\d+(?:\.\d{1,2})?$/.test(cleaned)) return null;
  const n = Number(cleaned);
  return Number.isFinite(n) ? n : null;
}

async function compressImage(file: File): Promise<Omit<Uploaded, "id" | "name">> {
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) throw new Error("type");
  if (file.size > 12 * 1024 * 1024) throw new Error("size");
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Error("type");
  }
  let maxDim = 1400;
  let quality = 0.85;
  try {
    for (let attempt = 0; attempt < 5; attempt += 1) {
      const scale = Math.min(1, maxDim / Math.max(bitmap.width, bitmap.height));
      const w = Math.max(1, Math.round(bitmap.width * scale));
      const h = Math.max(1, Math.round(bitmap.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("type");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(bitmap, 0, 0, w, h);
      const dataUrl = canvas.toDataURL("image/jpeg", quality);
      const base64 = dataUrl.slice(dataUrl.indexOf(",") + 1);
      if (base64.length <= 1_050_000 || attempt === 4) {
        return { dataUrl, base64, mediaType: "image/jpeg" };
      }
      maxDim = Math.round(maxDim * 0.8);
      quality = Math.max(0.65, quality - 0.06);
    }
  } finally {
    bitmap.close?.();
  }
  throw new Error("size");
}

function fieldsFromExpected(ex: Record<string, unknown>): ExtractionFields {
  const asString = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);
  const it = asString(ex.incident_type);
  const ch = asString(ex.channel);
  return {
    incident_type: it === "upi" || it === "bank_transfer" || it === "card" || it === "other" ? it : null,
    amount: typeof ex.amount === "number" && Number.isFinite(ex.amount) ? ex.amount : null,
    occurred_at: asString(ex.occurred_at) ?? asString(ex.occurred_at_ist),
    utr: asString(ex.utr),
    payee: asString(ex.payee),
    bank: asString(ex.bank),
    suspects: Array.isArray(ex.suspects) ? ex.suspects.filter((s): s is string => typeof s === "string") : [],
    channel: ch === "call" || ch === "whatsapp" || ch === "sms" || ch === "app" || ch === "link" || ch === "other" ? ch : null,
    credential_compromised: typeof ex.credential_compromised === "boolean" ? ex.credential_compromised : null,
    evidence_notes: null,
  };
}

const RECOGNIZED_KEYS = [
  "incident_type",
  "amount",
  "occurred_at",
  "utr",
  "payee",
  "bank",
  "suspects",
  "channel",
  "credential_compromised",
] as const;

function recognizedFromExpected(fields: ExtractionFields): string[] {
  return RECOGNIZED_KEYS.filter((k) => {
    const v = fields[k];
    return v !== null && v !== undefined && !(Array.isArray(v) && v.length === 0);
  });
}

type PrefillSource = "ai" | "sample" | "manual";

export default function Start() {
  const { t, lang } = useLang();
  const health = useHealth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const sampleKey = searchParams.get("sample");

  const [stage, setStage] = useState<"add" | "reading" | "confirm">("add");
  const [images, setImages] = useState<Uploaded[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [readingSlow, setReadingSlow] = useState(false);
  const [prefillSource, setPrefillSource] = useState<PrefillSource>("manual");
  const [noticeKey, setNoticeKey] = useState<StringKey>("prefillManual");
  const [recognized, setRecognized] = useState<Set<string>>(new Set());
  const [sampleLabel, setSampleLabel] = useState<string | null>(null);
  const [ai, setAi] = useState<AIConfig>(() => getAIConfig());
  const [aiError, setAiError] = useState<string | null>(null);

  const [form, setForm] = useState<FormState>(() => ({
    incident_type: "",
    amount: "",
    occurred_at: nowIstInput(),
    utr: "",
    payee: "",
    bank: "",
    suspects: [],
    channel: "",
    cred: "no",
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const autoRan = useRef(false);
  const sampleEntryRef = useRef<SampleExpected | null>(null);

  const hasOwnKey = ai.key.trim().length > 0;
  const hasServerKey = health?.capabilities.serverKey === true;
  const extractOff = health !== null && !hasServerKey && !hasOwnKey;
  const usingOwnKey = hasOwnKey;
  const usingServerKey = !hasOwnKey && hasServerKey;

  function updateAI(patch: Partial<AIConfig>) {
    setAi((prev) => {
      const next = { ...prev, ...patch };
      saveAIConfig(next);
      return next;
    });
  }

  function clearAIKey() {
    updateAI({ key: "" });
  }

  // ---- apply an extraction draft to the form --------------------------------
  function applyFields(fields: ExtractionFields, rec: string[], source: PrefillSource, notice: StringKey) {
    setPrefillSource(source);
    setRecognized(new Set(rec));
    setNoticeKey(notice);
    setErrors({});
    setFormError(null);
    setForm({
      incident_type: fields.incident_type ?? "",
      amount: fields.amount !== null ? formatInr(fields.amount) : "",
      occurred_at: isoToIstInput(fields.occurred_at),
      utr: fields.utr ?? "",
      payee: fields.payee ?? "",
      bank: fields.bank ?? "",
      suspects: fields.suspects ?? [],
      channel: fields.channel ?? "",
      cred:
        fields.credential_compromised === true
          ? "yes"
          : fields.credential_compromised === false
            ? "no"
            : source === "manual"
              ? "no"
              : "unsure",
    });
  }

  async function extractImages(imgs: Uploaded[], sampleEntry: SampleExpected | null) {
    setStage("reading");
    setReadingSlow(false);
    setFormError(null);
    const slowTimer = window.setTimeout(() => setReadingSlow(true), 6000);
    try {
      const res = await api.extract(imgs.map((i) => ({ mediaType: i.mediaType, dataBase64: i.base64 })));
      if (res.ok && res.fields) {
        applyFields(res.fields, res.recognized ?? [], "ai", "prefillAI");
      } else if (sampleEntry) {
        const fields = fieldsFromExpected(sampleEntry.expected);
        applyFields(fields, recognizedFromExpected(fields), "sample", "prefillSample");
      } else {
        const notice: StringKey =
          res.error === "extract_unavailable"
            ? "extractUnavailable"
            : res.error === "bad_key"
              ? "extractBadKey"
              : res.error === "rate_limited"
                ? "extractRateLimited"
                : "extractFailed";
        applyFields(EMPTY_FIELDS, [], "manual", notice);
      }
    } catch (e) {
      const tooLarge = e instanceof ApiError && (e.status === 413 || e.code === "too_large");
      if (sampleEntry) {
        const fields = fieldsFromExpected(sampleEntry.expected);
        applyFields(fields, recognizedFromExpected(fields), "sample", "prefillSample");
      } else {
        applyFields(EMPTY_FIELDS, [], "manual", "extractFailed");
        if (tooLarge) setFormError(t("errExtractTooLarge"));
      }
    } finally {
      clearTimeout(slowTimer);
      setStage("confirm");
    }
  }

  // ---- sample auto-load ------------------------------------------------------
  useEffect(() => {
    if (!sampleKey || autoRan.current) return;
    autoRan.current = true;
    (async () => {
      try {
        const res = await fetch("/samples/expected.json");
        if (!res.ok) throw new Error("samples");
        const data = (await res.json()) as SampleMap;
        const entry = data[sampleKey];
        if (!entry) {
          setStage("add");
          return;
        }
        sampleEntryRef.current = entry;
        setSampleLabel(entry.label);
        setStage("reading");
        const imgs: Uploaded[] = [];
        for (const f of entry.files) {
          const blob = await (await fetch(`/samples/${f}`)).blob();
          const file = new File([blob], f, { type: blob.type || "image/png" });
          const c = await compressImage(file);
          imgs.push({ id: `${f}-${Math.random().toString(36).slice(2, 8)}`, name: f, ...c });
        }
        setImages(imgs);
        await extractImages(imgs, entry);
      } catch {
        setStage("add");
        setUploadError(lang === "hi" ? "सैंपल लोड नहीं हो सका। तस्वीरें खुद चुनें।" : "The sample couldn’t be loaded. Please add a screenshot yourself.");
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sampleKey]);

  // ---- file handling ---------------------------------------------------------
  async function addFiles(list: FileList | File[]) {
    setUploadError(null);
    const files = Array.from(list);
    if (!files.length) return;
    const room = 4 - images.length;
    if (room <= 0) {
      setUploadError(t("uploadLimit"));
      return;
    }
    const next: Uploaded[] = [];
    let firstError: string | null = null;
    for (const f of files.slice(0, room)) {
      try {
        const c = await compressImage(f);
        next.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, name: f.name, ...c });
      } catch (e) {
        const code = (e as Error).message;
        firstError = code === "type" ? t("uploadBadType") : t("uploadTooBig");
      }
    }
    if (files.length > room) firstError = t("uploadLimit");
    if (next.length) setImages((prev) => [...prev, ...next].slice(0, 4));
    setUploadError(firstError);
  }

  function onPick(e: ChangeEvent<HTMLInputElement>) {
    if (e.target.files?.length) void addFiles(e.target.files);
    e.target.value = "";
  }

  function onDrop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer?.files?.length) void addFiles(e.dataTransfer.files);
  }

  function removeImage(id: string) {
    setImages((prev) => prev.filter((i) => i.id !== id));
    setUploadError(null);
  }

  function startManual() {
    applyFields(EMPTY_FIELDS, [], "manual", prefillSource === "sample" ? "prefillSample" : "prefillManual");
    if (sampleEntryRef.current && sampleKey) {
      // A sample was loaded but the user wants to type: still mark sample so the fallback facts are clear.
      const fields = fieldsFromExpected(sampleEntryRef.current.expected);
      applyFields(fields, recognizedFromExpected(fields), "sample", "prefillSample");
    } else {
      // keep "now" as a friendly default for manual entry
      setForm((f) => ({ ...f, occurred_at: f.occurred_at || nowIstInput() }));
    }
    setStage("confirm");
  }

  function startReading() {
    if (!images.length) return;
    void extractImages(images, sampleKey ? sampleEntryRef.current : null);
  }

  // ---- form helpers ----------------------------------------------------------
  function setField<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((prev) => {
      if (!prev[key as string]) return prev;
      const next = { ...prev };
      delete next[key as string];
      return next;
    });
  }

  function updateSuspect(index: number, value: string) {
    setForm((f) => ({ ...f, suspects: f.suspects.map((s, i) => (i === index ? value : s)) }));
    setErrors((prev) => {
      if (!prev.suspects) return prev;
      const next = { ...prev };
      delete next.suspects;
      return next;
    });
  }

  function addSuspect() {
    setForm((f) => (f.suspects.length >= 8 ? f : { ...f, suspects: [...f.suspects, ""] }));
  }

  function removeSuspect(index: number) {
    setForm((f) => ({ ...f, suspects: f.suspects.filter((_, i) => i !== index) }));
  }

  function validate(): Record<string, string> {
    const errs: Record<string, string> = {};
    if (!form.incident_type) errs.incident_type = t("errIncident");
    const amount = parseAmount(form.amount);
    if (amount === null) errs.amount = t("errAmountRequired");
    else if (amount <= 0 || BigInt(Math.round(amount)) > AMOUNT_LIMIT) errs.amount = t("errAmountRange");
    if (!form.occurred_at) errs.occurred_at = t("errOccurredRequired");
    else {
      const ms = istInputToMs(form.occurred_at);
      if (ms !== null && ms > Date.now() + 15 * 60 * 1000) errs.occurred_at = t("errOccurredFuture");
    }
    return errs;
  }

  function focusFirstError(errs: Record<string, string>) {
    const order = ["incident_type", "amount", "occurred_at", "utr", "payee", "bank", "channel", "suspects", "cred"];
    const first = order.find((k) => errs[k]);
    if (!first) return;
    window.setTimeout(() => {
      const wrap = document.querySelector<HTMLElement>(`[data-field="${first}"]`);
      if (wrap) {
        wrap.scrollIntoView({ behavior: "smooth", block: "center" });
        const target = wrap.querySelector<HTMLElement>("input:not([type=radio]), input[type=radio]:checked, input[type=radio], button");
        target?.focus({ preventScroll: true });
      }
    }, 30);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    const errs = validate();
    if (Object.keys(errs).length) {
      setErrors(errs);
      focusFirstError(errs);
      return;
    }
    const amount = parseAmount(form.amount);
    if (amount === null || !form.incident_type) return;

    setSubmitting(true);
    try {
      const res = await api.createCase({
        details: {
          incident_type: form.incident_type,
          amount,
          occurred_at: form.occurred_at,
          utr: form.utr.trim() || null,
          payee: form.payee.trim() || null,
          bank: form.bank.trim() || null,
          suspects: form.suspects.map((s) => s.trim()).filter(Boolean),
          channel: form.channel || null,
          credential_compromised: form.cred !== "no",
        },
        isSample: Boolean(sampleKey) || undefined,
      });
      saveAIConfig(ai);
      saveCaseState(res.state);
      navigate(`/case/${res.caseId}`, { state: { justCreated: true } });
    } catch (err) {
      if (err instanceof ApiError && err.code === "validation" && Array.isArray(err.data.errors)) {
        const serverErrs: Record<string, string> = {};
        for (const raw of err.data.errors as Array<{ field?: string; code?: string; message?: string }>) {
          const field = raw.field ?? "form";
          const code = raw.code ?? "";
          let msg = raw.message ?? t("errGenericForm");
          if (field === "incident_type") msg = t("errIncident");
          else if (field === "amount") msg = code === "range" ? t("errAmountRange") : t("errAmountRequired");
          else if (field === "occurred_at")
            msg = code === "future" ? t("errOccurredFuture") : code === "too_old" ? t("errOccurredOld") : t("errOccurredRequired");
          serverErrs[field] = msg;
        }
        setErrors(serverErrs);
        if (Object.keys(serverErrs).length) {
          setFormError(t("errGenericForm"));
          focusFirstError(serverErrs);
        } else {
          setFormError(t("errGenericForm"));
        }
      } else if (err instanceof ApiError && (err.status === 413 || err.code === "too_large")) {
        setFormError(t("errExtractTooLarge"));
      } else {
        setFormError(t("errCreate"));
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setSubmitting(false);
    }
  }

  const badge = (field: string) => {
    if (!recognized.has(field) || prefillSource === "manual") return null;
    const label = prefillSource === "ai" ? t("fromScreenshot") : t("prefillSampleLabel");
    return (
      <span className={`badge ${prefillSource === "ai" ? "badge-ai" : "badge-sample"}`}>
        {prefillSource === "ai" ? <Sparkle size={12} /> : <Check size={12} />} {label}
      </span>
    );
  };

  const typeOptions: Array<{ value: IncidentType; label: string; sub?: string }> = [
    { value: "upi", label: t("typeUpi") },
    { value: "bank_transfer", label: t("typeBank"), sub: t("typeBankSub") },
    { value: "card", label: t("typeCard") },
    { value: "other", label: t("typeOther") },
  ];
  const channelOptions: Array<{ value: Channel | ""; label: string }> = [
    { value: "call", label: t("channelCall") },
    { value: "whatsapp", label: t("channelWhatsapp") },
    { value: "sms", label: t("channelSms") },
    { value: "app", label: t("channelApp") },
    { value: "link", label: t("channelLink") },
    { value: "other", label: t("channelOther") },
    { value: "", label: t("channelUnknown") },
  ];
  const credOptions: Array<{ value: Cred; label: string }> = [
    { value: "no", label: t("credNo") },
    { value: "yes", label: t("credYes") },
    { value: "unsure", label: t("credUnsure") },
  ];

  const stepIndex = stage === "confirm" ? 1 : 0;
  const steps: Array<{ label: string }> = [{ label: t("stepAdd") }, { label: t("stepCheck") }, { label: t("stepPlan") }];

  return (
    <div className="page start-page">
      <div className="container container-narrow">
        <Link to="/" className="crumb">
          <ArrowLeft size={15} /> {t("backHome")}
        </Link>
        <header className="page-head">
          <p className="eyebrow">{t("startEyebrow")}</p>
          <h1>{stage === "confirm" ? t("formTitle") : t("startTitle")}</h1>
          <p className="lede">{stage === "confirm" ? t("formLede") : t("startLede")}</p>
        </header>

        <ol className="stepper" aria-label={t("startTitle")}>
          {steps.map((s, i) => (
            <li key={i} className={i === stepIndex ? "is-active" : i < stepIndex ? "is-done" : ""} aria-current={i === stepIndex ? "step" : undefined}>
              <span className="stepper-num">{i < stepIndex ? <Check size={13} /> : i + 1}</span>
              <span className="stepper-label">{s.label}</span>
            </li>
          ))}
        </ol>

        {stage === "add" && (
          <>
          <section className="panel key-panel" aria-labelledby="key-title">
            <h2 id="key-title" className="panel-title">{t("apiKeyTitle")}</h2>
            <p className="panel-lede">{t("apiKeyLede")}</p>
            <p className="key-status">
              <span className={`reminder-dot${usingOwnKey || usingServerKey ? " is-on" : ""}`} aria-hidden="true" />
              {usingOwnKey ? t("apiKeyUsingOwn") : usingServerKey ? t("apiKeyUsingServer") : t("apiKeyNone")}
            </p>
            <div className="grid-2">
              <div className="field">
                <div className="field-head">
                  <label className="field-label" htmlFor="ai-provider">{t("apiKeyProvider")}</label>
                </div>
                <select
                  id="ai-provider"
                  className="input"
                  value={ai.provider}
                  onChange={(e) => {
                    setAiError(null);
                    updateAI({ provider: e.target.value === "openai" ? ("openai" as AIProvider) : "gemini" });
                  }}
                >
                  <option value="gemini">{t("apiKeyProviderGemini")}</option>
                  <option value="openai">{t("apiKeyProviderOpenai")}</option>
                </select>
              </div>
              <div className="field">
                <div className="field-head">
                  <label className="field-label" htmlFor="ai-key">{t("apiKeyLabel")}</label>
                </div>
                <input
                  id="ai-key"
                  className="input input-mono"
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={t("apiKeyPh")}
                  value={ai.key}
                  onChange={(e) => {
                    setAiError(null);
                    updateAI({ key: e.target.value });
                  }}
                />
              </div>
            </div>
            <div className="grid-2">
              <div className="field">
                <div className="field-head">
                  <label className="field-label" htmlFor="ai-model">{t("apiKeyModel")} <span className="opt">({t("optional")})</span></label>
                </div>
                <input
                  id="ai-model"
                  className="input input-mono"
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={ai.provider === "gemini" ? t("apiKeyModelPhGemini") : t("apiKeyModelPhOpenai")}
                  value={ai.model}
                  onChange={(e) => updateAI({ model: e.target.value })}
                />
              </div>
              {ai.provider === "openai" && (
                <div className="field">
                  <div className="field-head">
                    <label className="field-label" htmlFor="ai-base">{t("apiKeyBaseUrl")} <span className="opt">({t("optional")})</span></label>
                  </div>
                  <input
                    id="ai-base"
                    className="input input-mono"
                    type="url"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="https://api.openai.com/v1"
                    value={ai.baseUrl}
                    onChange={(e) => updateAI({ baseUrl: e.target.value })}
                  />
                </div>
              )}
            </div>
            {aiError && <p className="field-error" role="alert">{aiError}</p>}
            <div className="key-actions">
              {ai.provider === "gemini" ? (
                <a className="text-link" href={GEMINI_KEY_URL} target="_blank" rel="noopener noreferrer">
                  {t("apiKeyGetGemini")} ↗
                </a>
              ) : (
                <span className="field-fine">{t("apiKeyOpenaiHint")}</span>
              )}
              {ai.key && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearAIKey}>
                  {t("apiKeyClear")}
                </button>
              )}
            </div>
            <p className="field-fine">{t("apiKeyPrivacy")}</p>
          </section>

          <section className="panel" aria-labelledby="upload-title">
            <h2 id="upload-title" className="panel-title">{t("uploadTitle")}</h2>
            <p className="panel-lede">{t("uploadLede")}</p>

            {images.length > 0 && (
              <ul className="thumb-grid" aria-label={t("attachedCount", { n: images.length })}>
                {images.map((img) => (
                  <li key={img.id} className="thumb">
                    <img src={img.dataUrl} alt={img.name} />
                    <button
                      type="button"
                      className="thumb-remove"
                      onClick={() => removeImage(img.id)}
                      aria-label={`${t("uploadRemove")}: ${img.name}`}
                    >
                      <X size={15} />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {images.length < 4 && (
              <label
                className={`dropzone${dragging ? " is-dragging" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  multiple
                  className="sr-only"
                  onChange={onPick}
                  aria-label={t("uploadPick")}
                />
                <span className="dropzone-icon"><Camera size={26} /></span>
                <span className="dropzone-title">{t("uploadPick")}</span>
                <span className="dropzone-hint">{t("uploadHint")}</span>
                <span className="dropzone-drop">{t("uploadDrop")}</span>
              </label>
            )}

            {uploadError && (
              <p className="inline-alert" role="alert"><Alert size={17} /> {uploadError}</p>
            )}

            {extractOff && (
              <div className="notice notice-warn" role="status">
                <Alert size={19} />
                <p>{t("uploadExtractOff")}</p>
              </div>
            )}

            <div className="stack-actions">
              {images.length > 0 ? (
                extractOff ? (
                  <button type="button" className="btn btn-primary btn-lg btn-block" onClick={startManual}>
                    {t("uploadContinue")} <ArrowRight size={18} />
                  </button>
                ) : (
                  <button type="button" className="btn btn-primary btn-lg btn-block" onClick={startReading}>
                    {t("uploadRead")} <ArrowRight size={18} />
                  </button>
                )
              ) : (
                <button type="button" className="btn btn-primary btn-lg btn-block" disabled aria-disabled="true">
                  {extractOff ? t("uploadContinue") : t("uploadRead")} <ArrowRight size={18} />
                </button>
              )}
              <button type="button" className="btn btn-ghost btn-block" onClick={startManual}>
                {t("uploadManual")}
              </button>
            </div>
          </section>
          </>
        )}

        {stage === "reading" && (
          <section className="panel reading-panel" aria-live="polite" aria-busy="true">
            {images.length > 0 && (
              <div className="reading-thumbs" aria-hidden="true">
                {images.slice(0, 3).map((img) => (
                  <img key={img.id} src={img.dataUrl} alt="" />
                ))}
              </div>
            )}
            <span className="spinner" aria-hidden="true" />
            <h2 className="panel-title">{t("readingTitle")}</h2>
            <p className="panel-lede">{t("readingBody")}</p>
            {readingSlow && <p className="reading-slow">{t("readingSlow")}</p>}
          </section>
        )}

        {stage === "confirm" && (
          <form className="confirm-form" onSubmit={onSubmit} noValidate>
            <div className={`notice ${prefillSource === "manual" && (noticeKey === "extractFailed" || noticeKey === "extractUnavailable") ? "notice-warn" : prefillSource === "sample" ? "notice-sample" : "notice-info"}`} role="status">
              {prefillSource === "ai" ? <Sparkle size={19} /> : prefillSource === "sample" ? <Check size={19} /> : <Alert size={19} />}
              <p>{t(noticeKey)}</p>
            </div>

            <div className="attached-strip">
              <div className="attached-thumbs" aria-hidden="true">
                {images.slice(0, 4).map((img) => (
                  <img key={img.id} src={img.dataUrl} alt="" />
                ))}
              </div>
              <span className="attached-text">
                {sampleLabel ? `${sampleLabel} · ` : ""}
                {t("attachedCount", { n: images.length })}
              </span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setStage("add")}>
                {t("changeScreenshots")}
              </button>
            </div>

            {formError && (
              <div className="notice notice-error" role="alert">
                <Alert size={19} />
                <p>{formError}</p>
              </div>
            )}

            {/* Group: the payment */}
            <fieldset className="form-card">
              <legend className="form-card-title">
                <span className="form-card-num">1</span> {lang === "hi" ? "भुगतान की जानकारी" : "The payment"}
              </legend>

              <div className="field" data-field="incident_type">
                <div className="field-head">
                  <span className="field-label" id="incident-label">{t("fieldIncidentType")} <span className="req">*</span></span>
                  {badge("incident_type")}
                </div>
                <div className="type-grid" role="radiogroup" aria-labelledby="incident-label" aria-invalid={Boolean(errors.incident_type)} aria-describedby={errors.incident_type ? "err-incident_type" : undefined}>
                  {typeOptions.map((opt) => (
                    <label key={opt.value} className={`type-option${form.incident_type === opt.value ? " is-checked" : ""}`}>
                      <input
                        type="radio"
                        name="incident_type"
                        value={opt.value}
                        checked={form.incident_type === opt.value}
                        onChange={() => setField("incident_type", opt.value)}
                      />
                      <span className="radio-dot" aria-hidden="true" />
                      <span className="type-option-text">
                        <strong>{opt.label}</strong>
                        {opt.sub && <small>{opt.sub}</small>}
                      </span>
                    </label>
                  ))}
                </div>
                {errors.incident_type && <p className="field-error" id="err-incident_type" role="alert">{errors.incident_type}</p>}
              </div>

              <div className="grid-2">
                <div className="field" data-field="amount">
                  <div className="field-head">
                    <label className="field-label" htmlFor="f-amount">{t("fieldAmount")} <span className="req">*</span></label>
                    {badge("amount")}
                  </div>
                  <div className={`input-affix${errors.amount ? " has-error" : ""}`}>
                    <span className="affix" aria-hidden="true">₹</span>
                    <input
                      id="f-amount"
                      className="input input-amount"
                      type="text"
                      inputMode="decimal"
                      autoComplete="off"
                      placeholder={t("fieldAmountPh")}
                      value={form.amount}
                      onChange={(e) => setField("amount", e.target.value)}
                      aria-invalid={Boolean(errors.amount)}
                      aria-describedby={errors.amount ? "err-amount" : undefined}
                    />
                  </div>
                  {errors.amount && <p className="field-error" id="err-amount" role="alert">{errors.amount}</p>}
                </div>

                <div className="field" data-field="occurred_at">
                  <div className="field-head">
                    <label className="field-label" htmlFor="f-when">{t("fieldOccurred")} <span className="req">*</span></label>
                    {badge("occurred_at")}
                  </div>
                  <input
                    id="f-when"
                    className={`input${errors.occurred_at ? " has-error" : ""}`}
                    type="datetime-local"
                    value={form.occurred_at}
                    max={nowIstInput()}
                    onChange={(e) => setField("occurred_at", e.target.value)}
                    aria-invalid={Boolean(errors.occurred_at)}
                    aria-describedby={errors.occurred_at ? "err-occurred_at" : "hint-occurred_at"}
                  />
                  <p className="field-hint" id="hint-occurred_at">{t("fieldOccurredHint")}</p>
                  {errors.occurred_at && <p className="field-error" id="err-occurred_at" role="alert">{errors.occurred_at}</p>}
                </div>
              </div>

              <div className="grid-2">
                <div className="field" data-field="utr">
                  <div className="field-head">
                    <label className="field-label" htmlFor="f-utr">{t("fieldUtr")} <span className="opt">({t("optional")})</span></label>
                    {badge("utr")}
                  </div>
                  <input
                    id="f-utr"
                    className="input input-mono"
                    type="text"
                    autoComplete="off"
                    autoCapitalize="characters"
                    spellCheck={false}
                    placeholder={t("fieldUtrPh")}
                    value={form.utr}
                    onChange={(e) => setField("utr", e.target.value)}
                  />
                </div>

                <div className="field" data-field="payee">
                  <div className="field-head">
                    <label className="field-label" htmlFor="f-payee">{t("fieldPayee")} <span className="opt">({t("optional")})</span></label>
                    {badge("payee")}
                  </div>
                  <input
                    id="f-payee"
                    className="input"
                    type="text"
                    autoComplete="off"
                    placeholder={t("fieldPayeePh")}
                    value={form.payee}
                    onChange={(e) => setField("payee", e.target.value)}
                  />
                </div>
              </div>

              <div className="field" data-field="bank">
                <div className="field-head">
                  <label className="field-label" htmlFor="f-bank">{t("fieldBank")} <span className="opt">({t("optional")})</span></label>
                  {badge("bank")}
                </div>
                <input
                  id="f-bank"
                  className="input"
                  type="text"
                  autoComplete="off"
                  placeholder={t("fieldBankPh")}
                  value={form.bank}
                  onChange={(e) => setField("bank", e.target.value)}
                />
              </div>
            </fieldset>

            {/* Group: who and how */}
            <fieldset className="form-card">
              <legend className="form-card-title">
                <span className="form-card-num">2</span> {lang === "hi" ? "किसने और कैसे धोखा दिया" : "Who reached you, and how"}
              </legend>

              <div className="field" data-field="channel">
                <div className="field-head">
                  <span className="field-label" id="channel-label">{t("fieldChannel")} <span className="opt">({t("optional")})</span></span>
                  {badge("channel")}
                </div>
                <div className="chip-group" role="radiogroup" aria-labelledby="channel-label">
                  {channelOptions.map((opt) => (
                    <label key={opt.value || "unknown"} className={`chip${form.channel === opt.value ? " is-checked" : ""}`}>
                      <input
                        type="radio"
                        name="channel"
                        value={opt.value}
                        checked={form.channel === opt.value}
                        onChange={() => setField("channel", opt.value)}
                      />
                      {opt.label}
                    </label>
                  ))}
                </div>
              </div>

              <div className="field" data-field="suspects">
                <div className="field-head">
                  <span className="field-label">{t("fieldSuspects")} <span className="opt">({t("optional")})</span></span>
                  {badge("suspects")}
                </div>
                <p className="field-hint" id="hint-suspects">{t("fieldSuspectsHint")}</p>
                <div className="suspect-list">
                  {form.suspects.map((s, i) => (
                    <div className="suspect-row" key={i}>
                      <input
                        className="input"
                        type="text"
                        autoComplete="off"
                        placeholder={t("suspectPh")}
                        value={s}
                        aria-label={`${t("fieldSuspects")} ${i + 1}`}
                        onChange={(e) => updateSuspect(i, e.target.value)}
                      />
                      <button
                        type="button"
                        className="icon-btn"
                        onClick={() => removeSuspect(i)}
                        aria-label={`${t("removeSuspect")} ${i + 1}`}
                        title={t("removeSuspect")}
                      >
                        <Trash size={18} />
                      </button>
                    </div>
                  ))}
                  {form.suspects.length < 8 && (
                    <button type="button" className="btn btn-secondary btn-sm add-suspect" onClick={addSuspect}>
                      <Plus size={16} /> {t("addSuspect")}
                    </button>
                  )}
                </div>
              </div>

              <div className="field" data-field="cred">
                <div className="field-head">
                  <span className="field-label" id="cred-label">{t("fieldCred")}</span>
                  {badge("credential_compromised")}
                </div>
                <div className="segmented" role="radiogroup" aria-labelledby="cred-label">
                  {credOptions.map((opt) => (
                    <label key={opt.value} className={`segment${form.cred === opt.value ? " is-checked" : ""}${opt.value === "unsure" && form.cred === "unsure" ? " is-warn" : ""}`}>
                      <input
                        type="radio"
                        name="cred"
                        value={opt.value}
                        checked={form.cred === opt.value}
                        onChange={() => setField("cred", opt.value)}
                      />
                      {opt.label}
                    </label>
                  ))}
                </div>
                <p className="field-hint">{t("credHint")}</p>
              </div>
            </fieldset>

            <div className="submit-area">
              <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={submitting}>
                {submitting ? t("submitCreating") : t("submitCreate")} {!submitting && <ArrowRight size={19} />}
              </button>
              <p className="submit-note">{t("submitNote")}</p>
            </div>
          </form>
        )}

      </div>
    </div>
  );
}
