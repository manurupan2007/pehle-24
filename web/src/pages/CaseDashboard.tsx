import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ApiError,
  api,
  forgetToken,
  resolveToken,
  saveToken,
  type Phase,
  type PublicCase,
  type Step,
} from "../api";
import { useHealth } from "../health";
import { useLang } from "../i18n";
import { formatCountdown, formatIst, formatLeft, urgencyFromSeconds } from "../format";
import {
  Alert,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCircle,
  Clock,
  Copy,
  Doc,
  Phone,
  Shield,
  Sparkle,
  Trash,
  Volume,
} from "../components/Icons";

const PHASE_ORDER: Phase[] = ["now", "within_24h", "always"];
const POLL_MS = 60_000;

async function writeClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* fall through to legacy path */
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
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

type CopyBtnProps = { text: string; label: string; copiedLabel: string; failedLabel: string; className?: string };

function CopyButton({ text, label, copiedLabel, failedLabel, className = "btn btn-secondary btn-sm" }: CopyBtnProps) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<number | null>(null);
  useEffect(() => () => { if (timer.current) window.clearTimeout(timer.current); }, []);
  async function onClick() {
    const ok = await writeClipboard(text);
    setState(ok ? "copied" : "failed");
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 2400);
  }
  return (
    <button type="button" className={className} onClick={onClick}>
      {state === "copied" ? <Check size={15} /> : <Copy size={15} />}
      {state === "copied" ? copiedLabel : state === "failed" ? failedLabel : label}
    </button>
  );
}

type CaseState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "notfound" }
  | { kind: "error" }
  | { kind: "ready"; data: PublicCase; fetchedAt: number };

export default function CaseDashboard() {
  const { caseId = "" } = useParams();
  const navigate = useNavigate();
  const { t, lang, pick } = useLang();
  const health = useHealth();

  const [state, setState] = useState<CaseState>({ kind: "loading" });
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [openId, setOpenId] = useState<string | null>(null);
  const [busyStep, setBusyStep] = useState<string | null>(null);
  const [stepError, setStepError] = useState<{ stepId: string; message: string } | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [voiceError, setVoiceError] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const tokenRef = useRef<string | null>(null);
  const dataRef = useRef<{ data: PublicCase; fetchedAt: number } | null>(null);

  const stopAudio = useCallback(() => {
    if (audioRef.current) {
      try {
        audioRef.current.pause();
      } catch {
        /* ignore */
      }
      audioRef.current = null;
    }
  }, []);

  const load = useCallback(
    async (silent: boolean) => {
      const token = tokenRef.current;
      if (!token) {
        setState({ kind: "missing" });
        return;
      }
      try {
        const res = await api.getCase(caseId, token);
        saveToken(caseId, token);
        const snap = { data: res.case, fetchedAt: Date.now() };
        dataRef.current = snap;
        setState({ kind: "ready", ...snap });
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          if (!silent) setState({ kind: "notfound" });
          return;
        }
        if (!silent || !dataRef.current) setState({ kind: "error" });
      }
    },
    [caseId]
  );

  // Resolve token + initial fetch.
  useEffect(() => {
    tokenRef.current = resolveToken(caseId);
    setState({ kind: "loading" });
    setOpenId(null);
    setStepError(null);
    setVoiceError(false);
    dataRef.current = null;
    if (!tokenRef.current) {
      setState({ kind: "missing" });
      return;
    }
    void load(false);
  }, [caseId, load]);

  // 1-second tick for the countdown.
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  // Poll every 60 s while the tab is visible, and immediately when it becomes visible again.
  useEffect(() => {
    let last = Date.now();
    const maybeRefresh = () => {
      if (document.visibilityState !== "visible") return;
      last = Date.now();
      void load(true);
    };
    const id = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - last >= POLL_MS - 500) maybeRefresh();
    }, 5000);
    document.addEventListener("visibilitychange", maybeRefresh);
    window.addEventListener("online", maybeRefresh);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", maybeRefresh);
      window.removeEventListener("online", maybeRefresh);
    };
  }, [load]);

  // Stop audio on unmount.
  useEffect(() => () => stopAudio(), [stopAudio]);

  const data = state.kind === "ready" ? state.data : null;
  const fetchedAt = state.kind === "ready" ? state.fetchedAt : 0;

  // Auto-open the next step whenever it changes.
  const nextStepId = data?.nextStepId ?? null;
  useEffect(() => {
    setOpenId(nextStepId);
  }, [nextStepId]);

  // Keep the note draft in sync with whichever step is expanded.
  const openStep = data && openId ? data.steps.find((s) => s.id === openId) ?? null : null;
  useEffect(() => {
    setNoteDraft(openStep?.note ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openId, openStep?.note]);

  const remaining = useMemo(() => {
    if (!data) return 0;
    return data.remainingSeconds - (nowMs - fetchedAt) / 1000;
  }, [data, nowMs, fetchedAt]);

  if (state.kind === "loading") {
    return (
      <div className="page">
        <div className="container container-narrow">
          <div className="state-panel" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            <p>{t("caseLoading")}</p>
          </div>
        </div>
      </div>
    );
  }

  if (state.kind === "missing" || state.kind === "notfound" || state.kind === "error") {
    const missing = state.kind === "missing";
    return (
      <div className="page">
        <div className="container container-narrow">
          <div className="state-panel state-panel-card">
            <span className="state-icon"><Alert size={26} /></span>
            <h1>{missing ? t("caseMissingTitle") : state.kind === "notfound" ? t("caseNotFoundTitle") : t("errCreate")}</h1>
            <p>{missing ? t("caseMissingBody") : state.kind === "notfound" ? t("caseNotFoundBody") : t("stepError")}</p>
            <div className="state-actions">
              {state.kind === "error" && (
                <button type="button" className="btn btn-primary" onClick={() => void load(false)}>
                  {t("retry")}
                </button>
              )}
              <Link to="/start" className="btn btn-primary">
                {t("startNewPlan")} <ArrowRight size={17} />
              </Link>
              <Link to="/" className="btn btn-ghost">{t("backHome")}</Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const c = state.data;
  const urgent = urgencyFromSeconds(remaining);
  const expired = remaining <= 0;
  const complete = c.status === "complete";
  const portalDone = c.steps.some((s) => s.id === "portal_complaint" && s.done);
  const showVoice = health?.capabilities.voice === true;

  async function toggleStep(step: Step, done: boolean, note?: string) {
    const token = tokenRef.current;
    if (!token || busyStep) return;
    setBusyStep(step.id);
    setStepError(null);
    try {
      const res = await api.toggleStep(c.caseId, token, step.id, done, note ?? null);
      const snap = { data: res.case, fetchedAt: Date.now() };
      dataRef.current = snap;
      setState({ kind: "ready", ...snap });
      setNowMs(Date.now());
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        setStepError({ stepId: step.id, message: t("notFoundTitle") });
      } else {
        setStepError({ stepId: step.id, message: t("stepError") });
      }
    } finally {
      setBusyStep(null);
    }
  }

  async function listen() {
    const token = tokenRef.current;
    if (!token || voiceLoading) return;
    stopAudio();
    setVoiceError(false);
    setVoiceLoading(true);
    try {
      const res = await api.voice(c.caseId, token, lang === "hi" ? "hi" : "en");
      const audio = new Audio(`data:${res.contentType || "audio/mpeg"};base64,${res.audioBase64}`);
      audioRef.current = audio;
      audio.onerror = () => {
        setVoiceError(true);
      };
      await audio.play();
    } catch {
      setVoiceError(true);
    } finally {
      setVoiceLoading(false);
    }
  }

  async function doDelete() {
    const token = tokenRef.current;
    if (!token || deleting) return;
    setDeleting(true);
    setDeleteError(false);
    try {
      await api.deleteCase(c.caseId, token);
      forgetToken(c.caseId);
      stopAudio();
      navigate("/", { replace: true });
    } catch {
      setDeleteError(true);
      setDeleting(false);
    }
  }

  const phases = PHASE_ORDER.map((p) => ({
    phase: p,
    label: c.phaseLabels[p] ? pick(c.phaseLabels[p]) : p,
    steps: c.steps.filter((s) => s.phase === p),
  })).filter((g) => g.steps.length > 0);

  const tellText = c.pack.tell1930.join("\n");

  return (
    <div className={`page case-page urgency-${complete ? "done" : expired ? "expired" : urgent}`}>
      <div className="container container-case">
        <div className="case-top">
          <Link to="/" className="crumb">
            <ArrowLeft size={15} /> {t("backHome")}
          </Link>
          <div className="case-top-actions">
            <Link to={`/case/${c.caseId}/pack`} className="btn btn-secondary btn-sm">
              <Doc size={16} /> {t("packButton")}
            </Link>
          </div>
        </div>

        {/* ---------------------------------------------- deadline banner */}
        <section className={`deadline-card deadline-${complete ? "done" : expired ? "expired" : urgent}`} aria-live="polite">
          {complete ? (
            <>
              <p className="deadline-eyebrow"><CheckCircle size={16} /> {t("deadlineAllDoneEyebrow")}</p>
              <h1 className="deadline-title">{t("deadlineAllDoneTitle")}</h1>
              <p className="deadline-body">{t("deadlineAllDoneBody")}</p>
              <p className="deadline-meta">{t("deadlineWindowLabel")}: {formatIst(c.deadline, lang)}</p>
            </>
          ) : expired ? (
            <>
              <p className="deadline-eyebrow"><Alert size={16} /> {t("deadlinePassedEyebrow")}</p>
              <h1 className="deadline-title">{t("deadlinePassedTitle")}</h1>
              <p className="deadline-body">{t("deadlinePassedBody", { deadline: formatIst(c.deadline, lang) })}</p>
            </>
          ) : portalDone ? (
            <>
              <p className="deadline-eyebrow"><CheckCircle size={16} /> {t("deadlinePortalDone")}</p>
              <p className="deadline-body">{t("deadlinePortalDoneLine", { deadline: formatIst(c.deadline, lang) })}</p>
              <div className="deadline-row">
                <span className="deadline-left-pill"><Clock size={15} /> {t("deadlineLeftShort", { left: formatLeft(remaining, lang) })}</span>
              </div>
            </>
          ) : (
            <>
              <p className="deadline-eyebrow"><Clock size={16} /> {t("deadlineEyebrow")}</p>
              <div className="deadline-timer" role="timer" aria-label={t("deadlineEyebrow")}>
                {formatCountdown(remaining)}
              </div>
              <p className="deadline-body">{t("deadlineLine", { deadline: formatIst(c.deadline, lang) })}</p>
              <div className="deadline-bar" aria-hidden="true">
                <span style={{ width: `${Math.max(0, Math.min(100, (remaining / (24 * 3600)) * 100))}%` }} />
              </div>
            </>
          )}
          <p className="reminder-line">
            <span className={`reminder-dot${c.emailSet && c.workflowActive ? " is-on" : ""}`} aria-hidden="true" />
            {c.emailSet && c.workflowActive
              ? t("remindersOn", {
                  call: c.reminderPolicy.callEveryMinutes,
                  portal: c.reminderPolicy.portalEveryMinutes,
                })
              : c.emailSet
                ? t("remindersNoWorkflow")
                : t("remindersNone")}
          </p>
        </section>

        {/* ------------------------------------------------------ plan list */}
        <div className="plan-head">
          <div>
            <p className="eyebrow">{t("caseEyebrow")}</p>
            <h2 className="plan-title">{t("planTitle")}</h2>
          </div>
          <div className="plan-progress">
            <span>{t("planProgress", { done: c.doneCount, total: c.totalCount })}</span>
            <div className="progress-track" aria-hidden="true">
              <span style={{ width: `${c.totalCount ? (c.doneCount / c.totalCount) * 100 : 0}%` }} />
            </div>
          </div>
        </div>

        {phases.map((group) => (
          <section key={group.phase} className="phase-group" aria-label={group.label}>
            <h3 className="phase-label">{group.label}</h3>
            <ol className="step-list">
              {group.steps.map((s) => {
                const isNext = s.id === c.nextStepId;
                const isOpen = openId === s.id;
                const isBusy = busyStep === s.id;
                const err = stepError?.stepId === s.id ? stepError.message : null;
                const actionItems = s.actions[lang] ?? s.actions.en;
                const notePrompt = s.note_prompt ? pick(s.note_prompt) : t("noteOptional");
                const notePh = s.note_placeholder ? pick(s.note_placeholder) : "";
                const delay = { "--i": s.order } as CSSProperties;
                return (
                  <li
                    key={s.id}
                    className={`step-card${s.done ? " is-done" : ""}${isNext ? " is-next" : ""}${isOpen ? " is-open" : ""}`}
                    style={delay}
                  >
                    <div className="step-head">
                      <button
                        type="button"
                        className="step-toggle"
                        aria-expanded={isOpen}
                        aria-controls={`step-body-${s.id}`}
                        onClick={() => setOpenId(isOpen ? null : s.id)}
                      >
                        <span className={`step-num${s.done ? " is-done" : ""}`} aria-hidden="true">
                          {s.done ? <Check size={15} /> : s.order}
                        </span>
                        <span className="step-heading">
                          {isNext && !s.done && <span className="next-pill">{t("nextUp")}</span>}
                          <span className="step-title">{pick(s.title)}</span>
                          {s.done && s.doneAt && (
                            <span className="step-done-line">
                              {t("stepDoneAt", { time: formatIst(s.doneAt, lang) })}
                            </span>
                          )}
                          {!isOpen && !s.done && <span className="step-summary">{pick(s.summary)}</span>}
                        </span>
                      </button>
                      <button
                        type="button"
                        className={`step-check${s.done ? " is-done" : ""}`}
                        disabled={isBusy}
                        onClick={() => {
                          if (s.done) void toggleStep(s, false);
                          else if (isOpen) void toggleStep(s, true, noteDraft);
                          else void toggleStep(s, true);
                        }}
                        aria-label={s.done ? `${t("undoStep")}: ${pick(s.title)}` : `${t("markDoneGeneric")}: ${pick(s.title)}`}
                      >
                        {isBusy ? (
                          <span className="spinner spinner-sm" aria-hidden="true" />
                        ) : s.done ? (
                          <Check size={16} />
                        ) : (
                          <span className="check-empty" aria-hidden="true" />
                        )}
                        <span className="step-check-text">{s.done ? t("undoStep") : t("markDoneGeneric")}</span>
                      </button>
                    </div>

                    {isOpen && (
                      <div className="step-body" id={`step-body-${s.id}`}>
                        <p className="step-summary-open">{pick(s.summary)}</p>
                        <ul className="step-actions">
                          {actionItems.map((line, i) => (
                            <li key={i}>{line}</li>
                          ))}
                        </ul>

                        <div className="step-cta-row">
                          {s.cta && (
                            <a
                              href={s.cta.href}
                              className="btn btn-primary"
                              {...(s.cta.href.startsWith("http")
                                ? { target: "_blank", rel: "noopener noreferrer" }
                                : {})}
                            >
                              {s.cta.href.startsWith("tel:") ? <Phone size={17} /> : <ArrowUpRight size={17} />}
                              {pick(s.cta.label)}
                            </a>
                          )}
                          {isNext && showVoice && (
                            <button type="button" className="btn btn-secondary" onClick={() => void listen()} disabled={voiceLoading}>
                              <Volume size={17} />
                              {voiceLoading ? t("listening") : t("listen")}
                            </button>
                          )}
                        </div>
                        {voiceError && (
                          <p className="inline-alert" role="alert"><Alert size={16} /> {t("voiceError")}</p>
                        )}

                        {s.done && s.note && (
                          <p className="step-saved-note">{t("stepSavedNote", { note: s.note })}</p>
                        )}

                        {!s.done && (
                          <div className="note-box">
                            <label className="field-label" htmlFor={`note-${s.id}`}>{notePrompt}</label>
                            <textarea
                              id={`note-${s.id}`}
                              className="input textarea"
                              maxLength={80}
                              rows={2}
                              placeholder={notePh}
                              value={noteDraft}
                              onChange={(e) => setNoteDraft(e.target.value)}
                            />
                            <p className="field-fine">{t("noteSafety")}</p>
                          </div>
                        )}

                        {!s.done && (
                          <div className="step-foot">
                            <button
                              type="button"
                              className="btn btn-primary"
                              disabled={isBusy}
                              onClick={() => void toggleStep(s, true, noteDraft)}
                            >
                              {isBusy ? t("stepSaving") : (
                                <>
                                  <Check size={17} /> {pick(s.done_label)}
                                </>
                              )}
                            </button>
                          </div>
                        )}

                        {err && <p className="field-error" role="alert">{err}</p>}

                        {s.source && (
                          <p className="step-source">
                            <Shield size={14} />{" "}
                            <a href={s.source.url} target="_blank" rel="noopener noreferrer">
                              {s.source.short} <span aria-hidden="true">↗</span>
                            </a>
                          </p>
                        )}
                      </div>
                    )}
                    {!isOpen && err && (
                      <p className="field-error step-inline-err" role="alert">
                        {err}{" "}
                        <button type="button" className="text-link" onClick={() => setStepError(null)}>{t("close")}</button>
                      </p>
                    )}
                  </li>
                );
              })}
            </ol>
          </section>
        ))}

        {/* ---------------------------------------------- call + paste cards */}
        <div className="script-grid">
          <section className="script-card">
            <div className="script-head">
              <div>
                <h3><Phone size={18} /> {t("scriptTitle")}</h3>
                <p>{t("scriptLede")}</p>
              </div>
              <CopyButton text={tellText} label={t("copyText")} copiedLabel={t("copied")} failedLabel={t("copyFailed")} />
            </div>
            <ol className="script-lines">
              {c.pack.tell1930.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ol>
          </section>

          <section className="script-card">
            <div className="script-head">
              <div>
                <h3><Doc size={18} /> {t("narrativeTitle")}</h3>
                <p>{t("narrativeLede")}</p>
              </div>
              <CopyButton text={c.pack.narrative} label={t("copyText")} copiedLabel={t("copied")} failedLabel={t("copyFailed")} />
            </div>
            <pre className="narrative">{c.pack.narrative}</pre>
          </section>
        </div>
        <p className="script-note"><Sparkle size={14} /> {t("scriptEnglishNote")}</p>

        {/* --------------------------------------------------- pack + danger */}
        <div className="case-bottom">
          <Link to={`/case/${c.caseId}/pack`} className="btn btn-secondary">
            <Doc size={17} /> {t("openPack")}
          </Link>
          {c.evidenceCount > 0 && (
            <p className="evidence-line">{t("evidenceSaved", { n: c.evidenceCount })}</p>
          )}
        </div>

        <div className="danger-zone">
          <button type="button" className="link-danger" onClick={() => { setDeleteError(false); setConfirmDelete(true); }}>
            <Trash size={16} /> {t("deleteCase")}
          </button>
        </div>
        <p className="case-foot-note">{t("caseFooterNote")}</p>
      </div>

      {confirmDelete && (
        <div className="modal-backdrop" role="presentation" onClick={() => { if (!deleting) setConfirmDelete(false); }}>
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="del-title"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 id="del-title">{t("deleteConfirmTitle")}</h2>
            <p>{t("deleteConfirmBody")}</p>
            {deleteError && <p className="field-error" role="alert">{t("deleteError")}</p>}
            <div className="modal-actions">
              <button type="button" className="btn btn-secondary" autoFocus disabled={deleting} onClick={() => setConfirmDelete(false)}>
                {t("deleteConfirmNo")}
              </button>
              <button type="button" className="btn btn-danger" disabled={deleting} onClick={() => void doDelete()}>
                {deleting ? t("deleting") : t("deleteConfirmYes")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
