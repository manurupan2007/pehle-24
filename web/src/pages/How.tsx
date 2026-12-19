import { Link } from "react-router-dom";
import { useLang } from "../i18n";
import { OFFICIAL_SOURCES } from "../components/Shell";
import { Alert, ArrowRight, Check, Doc, Lock, Shield, Sparkle, Volume } from "../components/Icons";

const STACK = [
  {
    en: ["Amplify Hosting", "this installable app, cached for poor networks"],
    hi: ["Amplify Hosting", "यह इंस्टॉल-योग्य ऐप, कमज़ोर नेटवर्क के लिए कैश के साथ"],
  },
  {
    en: ["Lambda Function URL", "API, validation, playbook, complaint pack, voice"],
    hi: ["Lambda Function URL", "API, जाँच, प्लान, शिकायत pack, आवाज़"],
  },
  {
    en: ["Amazon Bedrock (Nova Lite)", "screenshots → draft JSON only"],
    hi: ["Amazon Bedrock (Nova Lite)", "सिर्फ़ स्क्रीनशॉट → मसौदा JSON"],
  },
  {
    en: ["DynamoDB + S3", "case state and private evidence, both expiring in 30 days"],
    hi: ["DynamoDB + S3", "केस की स्थिति और प्राइवेट सबूत, दोनों 30 दिन में ख़त्म"],
  },
  {
    en: ["Step Functions + SES", "wait on the two milestone steps and send reminders"],
    hi: ["Step Functions + SES", "दो मुख्य कदमों का इंतज़ार और रिमाइंडर ईमेल"],
  },
  {
    en: ["Amazon Polly", "read-aloud next step in Hindi and English"],
    hi: ["Amazon Polly", "अगला कदम हिंदी और अंग्रेज़ी में सुनाएं"],
  },
  {
    en: ["CloudWatch", "PII-free logs and alarms"],
    hi: ["CloudWatch", "PII रहित लॉग और अलर्ट"],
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
