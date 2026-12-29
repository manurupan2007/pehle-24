import { Link } from "react-router-dom";
import { useLang } from "../i18n";
import { OFFICIAL_SOURCES } from "../components/Shell";
import { Alert, ArrowRight, Check, Doc, Lock, Shield, Sparkle, Volume } from "../components/Icons";

const STACK = [
  {
    en: ["Vercel (static + functions)", "this installable app, cached for poor networks"],
    hi: ["Vercel (स्टैटिक + फ़ंक्शन)", "यह इंस्टॉल-योग्य ऐप, कमज़ोर नेटवर्क के लिए कैश के साथ"],
  },
  {
    en: ["Python API routes", "validation, playbook and complaint pack — no database"],
    hi: ["Python API रूट्स", "जाँच, प्लान और शिकायत pack — कोई डेटाबेस नहीं"],
  },
  {
    en: ["Google Gemini / OpenAI-compatible", "screenshots → draft JSON only"],
    hi: ["Google Gemini / OpenAI-संगत", "सिर्फ़ स्क्रीनशॉट → मसौदा JSON"],
  },
  {
    en: ["Your browser", "localStorage for the plan, speech synthesis for read-aloud"],
    hi: ["आपका ब्राउज़र", "प्लान के लिए localStorage, पढ़कर सुनाने के लिए स्पीच सिंथेसिस"],
  },
  {
    en: ["Private link", "plan state carried in the URL fragment (#s=…)"],
    hi: ["प्राइवेट लिंक", "प्लान की स्थिति URL fragment (#s=…) में"],
  },
];

export default function How() {
  const { t, lang } = useLang();
  const flows = [
    { icon: <Sparkle size={20} />, title: t("flow1Title"), body: t("flow1Body") },
    { icon: <Check size={20} />, title: t("flow2Title"), body: t("flow2Body") },
    { icon: <Shield size={20} />, title: t("flow3Title"), body: t("flow3Body") },
    { icon: <Volume size={20} />, title: t("flow4Title"), body: t("flow4Body") },
  ];
  const limits = [t("howLimit1"), t("howLimit2"), t("howLimit3"), t("howLimit4")];
  const dataPoints = [t("howData1"), t("howData2"), t("howData3")];

  return (
    <div className="page how-page">
      <div className="container container-narrow">
        <header className="page-head page-head-center">
          <p className="eyebrow">{t("howEyebrow")}</p>
          <h1>{t("howTitle")}</h1>
          <p className="lede">{t("howLede")}</p>
        </header>

        <section className="how-section" aria-labelledby="how-flow">
          <h2 id="how-flow" className="how-h2">{t("howFlowTitle")}</h2>
          <ol className="flow-list">
            {flows.map((f, i) => (
              <li key={i} className="flow-card">
                <div className="flow-top">
                  <span className="flow-num">0{i + 1}</span>
                  <span className="flow-icon">{f.icon}</span>
                </div>
                <h3>{f.title}</h3>
                <p>{f.body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="boundary" aria-labelledby="how-ai">
          <div className="boundary-mark" aria-hidden="true">
            <span>AI</span>
            <span className="boundary-arrow">→</span>
            <span>CODE</span>
          </div>
          <div>
            <h2 id="how-ai">{t("howAiTitle")}</h2>
            <p>{t("howAiBody")}</p>
          </div>
        </section>

        <section className="how-section" aria-labelledby="how-stack">
          <h2 id="how-stack" className="how-h2">{t("howStackTitle")}</h2>
          <p className="how-note">{t("howStackNote")}</p>
          <ul className="stack-list">
            {STACK.map((s) => (
              <li key={s.en[0]}>
                <strong>{lang === "hi" ? s.hi[0] : s.en[0]}</strong>
                <span>{lang === "hi" ? s.hi[1] : s.en[1]}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="how-section" aria-labelledby="how-data">
          <h2 id="how-data" className="how-h2"><Lock size={20} /> {t("howDataTitle")}</h2>
          <ul className="tick-list">
            {dataPoints.map((p, i) => (
              <li key={i}><span className="tick"><Check size={15} /></span><span>{p}</span></li>
            ))}
          </ul>
        </section>

        <section className="how-section" aria-labelledby="how-sources">
          <h2 id="how-sources" className="how-h2"><Doc size={20} /> {t("howSourcesTitle")}</h2>
          <ol className="source-list">
            {[t("howSource1"), t("howSource2"), t("howSource3"), t("howSource4")].map((text, i) => (
              <li key={i}>
                <p>{text}</p>
                <a href={OFFICIAL_SOURCES[i].url} target="_blank" rel="noopener noreferrer">
                  {OFFICIAL_SOURCES[i].short} <span aria-hidden="true">↗</span>
                </a>
              </li>
            ))}
          </ol>
        </section>

        <section className="limits" aria-labelledby="how-limits">
          <h2 id="how-limits"><Alert size={20} /> {t("howLimitsTitle")}</h2>
          <ul>
            {limits.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </section>

        <div className="how-cta">
          <Link to="/start" className="btn btn-primary btn-lg">
            {t("heroCta")} <ArrowRight size={19} />
          </Link>
        </div>
      </div>
    </div>
  );
}
