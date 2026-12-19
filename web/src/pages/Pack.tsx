import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api, resolveToken, saveToken, type PackFact, type PublicCase } from "../api";
import { useLang, type StringKey } from "../i18n";
import { formatIst, formatIstDate, formatLeft } from "../format";
import { Alert, ArrowLeft, Check, Copy, Doc, Mail, Print } from "../components/Icons";

const FACT_KEYS: Record<string, StringKey> = {
  Amount: "factAmount",
  "Date and time": "factWhen",
  Type: "factType",
  "UTR / reference": "factUtr",
  "Paid to": "factPayee",
  Bank: "factBank",
  "Suspect contacts": "factSuspects",
  "Reached you via": "factChannel",
  "Credential shared": "factCred",
};

// English value -> Hindi value for the few enumerated fact values the server emits.
const FACT_VALUE_HI: Record<string, string> = {
  Yes: "हाँ",
  No: "नहीं",
  "UPI transfer": "UPI ट्रांसफर",
  "Bank transfer": "बैंक ट्रांसफर",
  "Card transaction": "कार्ड ट्रांज़ैक्शन",
  "Something else": "कुछ और",
  "Phone or video call": "फ़ोन या वीडियो कॉल",
  WhatsApp: "व्हाट्सऐप",
  SMS: "SMS",
  "App or website": "ऐप या वेबसाइट",
  Link: "लिंक",
  Other: "अन्य",
};

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch {
      return false;
    }
  }
}

type LoadState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "notfound" }
  | { kind: "error" }
  | { kind: "ready"; data: PublicCase; fetchedAt: number };

export default function Pack() {
  const { caseId = "" } = useParams();
  const { t, lang } = useLang();
  const tokenRef = useRef<string | null>(null);
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [emailing, setEmailing] = useState(false);
  const [emailMsg, setEmailMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [copied, setCopied] = useState<"idle" | "ok" | "fail">("idle");
  const prevTitle = useRef<string>("");

  const fetchCase = useCallback(async () => {
    const token = tokenRef.current;
    if (!token) {
      setState({ kind: "missing" });
      return;
    }
    try {
      const res = await api.getCase(caseId, token);
      saveToken(caseId, token);
      setState({ kind: "ready", data: res.case, fetchedAt: Date.now() });
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setState({ kind: "notfound" });
      else setState({ kind: "error" });
    }
  }, [caseId]);

  useEffect(() => {
    tokenRef.current = resolveToken(caseId);
    void fetchCase();
  }, [caseId, fetchCase]);

  const data = state.kind === "ready" ? state.data : null;

  useEffect(() => {
    if (!prevTitle.current) prevTitle.current = document.title;
    if (data) document.title = `${t("packTitle")} · ${data.caseId} — ${t("brandName")}`;
    return () => {
      if (prevTitle.current) document.title = prevTitle.current;
    };
  }, [data, t]);

  const remaining = useMemo(() => {
    if (!data) return 0;
    return data.remainingSeconds - (Date.now() - (state.kind === "ready" ? state.fetchedAt : Date.now())) / 1000;
  }, [data, state]);

  useEffect(() => {
    if (!data) return;
    document.title = `${t("packTitle")} · ${data.caseId} — ${t("brandName")}`;
  }, [lang, data, t]);

  if (state.kind === "loading") {
    return (
      <div className="page">
        <div className="container container-narrow">
          <div className="state-panel" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            <p>{t("packLoading")}</p>
          </div>
        </div>
      </div>
    );
  }

  if (!data) {
    const missing = state.kind === "missing";
    const notfound = state.kind === "notfound";
    return (
      <div className="page">
        <div className="container container-narrow">
          <div className="state-panel state-panel-card">
            <span className="state-icon"><Alert size={26} /></span>
            <h1>{missing ? t("caseMissingTitle") : notfound ? t("caseNotFoundTitle") : t("errCreate")}</h1>
            <p>{missing ? t("caseMissingBody") : notfound ? t("caseNotFoundBody") : t("stepError")}</p>
            <div className="state-actions">
              {state.kind === "error" && (
                <button type="button" className="btn btn-primary" onClick={() => void fetchCase()}>{t("retry")}</button>
              )}
              <Link to="/start" className="btn btn-primary">
                {t("startNewPlan")}
              </Link>
              <Link to="/" className="btn btn-ghost">{t("backHome")}</Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const c = data;
  const expired = remaining <= 0;
  const urgent = !expired && remaining <= 6 * 3600;

  function factLabel(f: PackFact): string {
    const key = FACT_KEYS[f.label];
    return key ? t(key) : f.label;
  }
  function factValue(f: PackFact): string {
    if (lang !== "hi") return f.value;
    if (FACT_KEYS[f.label] === "factCred") return f.value === "Yes" ? t("factYes") : t("factNo");
    return FACT_VALUE_HI[f.value] ?? f.value;
  }
  function timelineLabel(label: string): string {
    if (label === "24-hour window closes") return `${t("timelineDeadline")} · ${formatIstDate(c.deadline, lang)}`;
    if (label.startsWith("Money left the account")) {
      const amount = c.pack.facts.find((x) => x.label === "Amount")?.value ?? "";
      return t("timelineMoneyLeft", { amount });
    }
    return label;
  }

  async function sendEmail() {
    const token = tokenRef.current;
    if (!token || emailing) return;
    setEmailing(true);
    setEmailMsg(null);
    try {
      const res = await api.emailPack(c.caseId, token);
      setEmailMsg({ ok: true, text: t("packEmailSent", { to: res.sentTo }) });
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) setEmailMsg({ ok: false, text: t("packEmailRate") });
      else if (e instanceof ApiError && e.code === "no_email") setEmailMsg({ ok: false, text: t("packNoEmail") });
      else setEmailMsg({ ok: false, text: t("packEmailError") });
    } finally {
      setEmailing(false);
    }
  }

  async function copyNarrative() {
    const ok = await copyText(c.pack.narrative);
    setCopied(ok ? "ok" : "fail");
    window.setTimeout(() => setCopied("idle"), 2200);
  }

  return (
    <div className="page pack-page">
      <div className="container container-pack">
        <div className="pack-toolbar no-print">
          <Link to={`/case/${c.caseId}`} className="btn btn-ghost btn-sm">
            <ArrowLeft size={16} /> {t("packBack")}
          </Link>
          <div className="pack-toolbar-actions">
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void copyNarrative()}>
              {copied === "ok" ? <Check size={16} /> : <Copy size={16} />}
              {copied === "ok" ? t("copied") : t("copyText")}
            </button>
            {c.emailSet && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => void sendEmail()} disabled={emailing}>
                <Mail size={16} /> {emailing ? t("packEmailing") : t("packEmail")}
              </button>
            )}
            <button type="button" className="btn btn-primary btn-sm" onClick={() => window.print()}>
              <Print size={16} /> {t("packPrint")}
            </button>
          </div>
        </div>
        {emailMsg && (
          <p className={`inline-alert no-print${emailMsg.ok ? " is-ok" : ""}`} role="status">
            {emailMsg.ok ? <Check size={16} /> : <Alert size={16} />} {emailMsg.text}
          </p>
        )}
        {copied === "fail" && <p className="inline-alert no-print" role="alert"><Alert size={16} /> {t("copyFailed")}</p>}

        <article className="sheet" aria-label={t("sheetTitle")}>
          <header className="sheet-head">
            <div className="sheet-brand">
              <span className="seal" aria-hidden="true">24</span>
              <div>
                <p className="sheet-doc-label">{t("sheetDocLabel")} · {c.caseId}</p>
                <h1 className="sheet-title">{t("sheetTitle")}</h1>
              </div>
            </div>
            <div className="sheet-meta">
              <span>{t("sheetGenerated", { when: formatIst(c.pack.generatedAt, lang) })}</span>
              {c.isSample && <span className="sheet-sample">{t("sampleCaseBadge")}</span>}
            </div>
          </header>

          {c.isSample && <p className="sheet-sample-note">{t("sampleCaseNote")}</p>}

          <p className={`sheet-deadline${expired ? " is-expired" : urgent ? " is-urgent" : ""}`}>
            {expired
              ? t("packDeadlinePassed", { deadline: formatIst(c.deadline, lang) })
              : urgent
                ? t("packDeadlineUrgent", {
                    left: formatLeft(remaining, lang),
                    deadline: formatIst(c.deadline, lang),
                  })
                : t("packDeadlineOk", { deadline: formatIst(c.deadline, lang) })}
          </p>

          <section className="sheet-section">
            <h2><span className="sheet-sec-num">01</span> {t("sectionFacts")}</h2>
            <dl className="sheet-facts">
              {c.pack.facts.map((f, i) => (
                <div key={i} className="sheet-fact">
                  <dt>{factLabel(f)}</dt>
                  <dd>{factValue(f)}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="sheet-section">
            <h2><span className="sheet-sec-num">02</span> {t("sectionTell")}</h2>
            <p className="sheet-sub">{t("sectionTellSub")}</p>
            <ol className="sheet-tell">
              {c.pack.tell1930.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ol>
          </section>

          <section className="sheet-section">
            <h2><span className="sheet-sec-num">03</span> {t("sectionNarrative")}</h2>
            <p className="sheet-sub">{t("sectionNarrativeSub")}</p>
            <pre className="sheet-narrative">{c.pack.narrative}</pre>
          </section>

          <section className="sheet-section sheet-two-col">
            <div>
              <h2><span className="sheet-sec-num">04</span> {t("sectionTimeline")}</h2>
              <ol className="sheet-timeline">
                {c.pack.timeline.map((e, i) => (
                  <li key={i}>
                    <span className="sheet-time">{e.at}</span>
                    <span>{timelineLabel(e.label)}</span>
                  </li>
                ))}
              </ol>
            </div>
            <div>
              <h2><span className="sheet-sec-num">05</span> {t("sectionEvidence")}</h2>
              <p className="sheet-sub">{t("sectionEvidenceSub")}</p>
              <ul className="sheet-checklist">
                {c.pack.evidenceChecklist.map((item, i) => (
                  <li key={i}><span className="sheet-box" aria-hidden="true" /> {item}</li>
                ))}
              </ul>
            </div>
          </section>

          <footer className="sheet-foot">
            <h2><Doc size={15} /> {t("sectionSources")}</h2>
            <ul className="sheet-sources">
              {c.pack.sources.map((s) => (
                <li key={s.id}>
                  <strong>{s.short}:</strong> {s.label}{" "}
                  <span className="sheet-url">{s.url}</span>
                </li>
              ))}
            </ul>
            <p className="sheet-disclaimer">{t("packFooterLine")}</p>
          </footer>
        </article>
      </div>
    </div>
  );
}
