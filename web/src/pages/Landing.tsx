import { Link } from "react-router-dom";
import { useLang } from "../i18n";
import { ArrowRight, ArrowUpRight, Check, Clock, Phone, Shield, Sparkle } from "../components/Icons";

const SAMPLES = [
  {
    key: "digital-arrest",
    num: "01",
    title: "sample1Title",
    body: "sample1Body",
    imgs: ["digital-arrest-1-bank-sms.png", "digital-arrest-2-video-call-chat.png"],
  },
  {
    key: "refund-scam",
    num: "02",
    title: "sample2Title",
    body: "sample2Body",
    imgs: ["refund-scam-1-payment.png", "refund-scam-2-whatsapp-chat.png"],
  },
  {
    key: "card-otp",
    num: "03",
    title: "sample3Title",
    body: "sample3Body",
    imgs: ["card-otp-1-bank-sms.png", "card-otp-2-sms-thread.png"],
  },
] as const;

export default function Landing() {
  const { t } = useLang();
  return (
    <div className="landing">
      {/* ------------------------------------------------------------ hero */}
      <section className="hero">
        <div className="container hero-grid">
          <div className="hero-copy">
            <p className="eyebrow">{t("heroEyebrow")}</p>
            <h1 className="hero-title">
              <span>{t("heroTitleA")}</span>
              <em>{t("heroTitleB")}</em>
            </h1>
            <p className="lede">{t("heroLede")}</p>
            <div className="hero-actions">
              <Link to="/start" className="btn btn-primary btn-lg">
                {t("heroCta")} <ArrowRight size={19} />
              </Link>
              <Link to="/start?sample=digital-arrest" className="text-link">
                {t("heroCtaSample")} <ArrowRight size={16} />
              </Link>
            </div>
            <ul className="trust-row">
              <li><Check size={16} /> {t("heroTrust1")}</li>
              <li><Check size={16} /> {t("heroTrust2")}</li>
              <li><Check size={16} /> {t("heroTrust3")}</li>
            </ul>
          </div>

          <div className="hero-art" aria-hidden="true">
            <div className="hero-card-back" />
            <div className="hero-card">
              <div className="hero-card-head">
                <span className="live-dot" />
                <span>{t("heroCardEyebrow")}</span>
                <span className="hero-card-circle">24</span>
              </div>
              <div className="hero-timer">17:42:09</div>
              <p className="hero-timer-label">{t("heroCardTimerLabel")}</p>
              <div className="perf" />
              <ol className="hero-list">
                <li>
                  <span className="hero-num">1</span>
                  <span>
                    <strong>{t("heroCardStep1")}</strong>
                    <small>{t("heroCardStep1Sub")}</small>
                  </span>
                </li>
                <li>
                  <span className="hero-num">2</span>
                  <span>
                    <strong>{t("heroCardStep2")}</strong>
                    <small>{t("heroCardStep2Sub")}</small>
                  </span>
                </li>
                <li>
                  <span className="hero-num">3</span>
                  <span>
                    <strong>{t("heroCardStep3")}</strong>
                    <small>{t("heroCardStep3Sub")}</small>
                  </span>
                </li>
              </ol>
              <div className="hero-card-foot">
                <Shield size={15} /> {t("heroCardFooter")}
              </div>
            </div>
            <div className="hero-stamp">{t("heroCardStamp")}</div>
          </div>
        </div>
      </section>

      {/* -------------------------------------------------- what you get */}
      <section className="section section-tight">
        <div className="container">
          <div className="section-head">
            <p className="eyebrow eyebrow-plain">{t("landingWhatEyebrow")}</p>
            <h2>{t("whatTitle")}</h2>
          </div>
          <div className="grid-3">
            <article className="feature-card">
              <div className="feature-top">
                <span className="feature-num">01</span>
                <span className="feature-icon"><Sparkle size={20} /></span>
              </div>
              <h3>{t("what1Title")}</h3>
              <p>{t("what1Body")}</p>
            </article>
            <article className="feature-card">
              <div className="feature-top">
                <span className="feature-num">02</span>
                <span className="feature-icon"><Check size={20} /></span>
              </div>
              <h3>{t("what2Title")}</h3>
              <p>{t("what2Body")}</p>
            </article>
            <article className="feature-card">
              <div className="feature-top">
                <span className="feature-num">03</span>
                <span className="feature-icon"><Clock size={20} /></span>
              </div>
              <h3>{t("what3Title")}</h3>
              <p>{t("what3Body")}</p>
            </article>
          </div>
        </div>
      </section>

      {/* --------------------------------------------- three official facts */}
      <section className="band-ink">
        <div className="container section">
          <div className="section-head section-head-dark">
            <p className="eyebrow eyebrow-light">{t("landingFirstAidEyebrow")}</p>
            <h2>{t("threeTitle")}</h2>
          </div>
          <ol className="fact-row">
            <li>
              <span className="fact-num">01</span>
              <h3>{t("three1Label")}</h3>
              <p>{t("three1Body")}</p>
            </li>
            <li>
              <span className="fact-num">02</span>
              <h3>{t("three2Label")}</h3>
              <p>{t("three2Body")}</p>
            </li>
            <li>
              <span className="fact-num">03</span>
              <h3>{t("three3Label")}</h3>
              <p>{t("three3Body")}</p>
            </li>
          </ol>
          <p className="fact-disclaimer">{t("threeDisclaimer")}</p>
        </div>
      </section>

      {/* ------------------------------------------------------ samples */}
      <section className="section">
        <div className="container">
          <div className="section-head">
            <p className="eyebrow eyebrow-plain">{t("landingSamplesEyebrow")}</p>
            <h2>{t("samplesTitle")}</h2>
            <p className="section-lede">{t("samplesLede")}</p>
          </div>
          <div className="sample-grid">
            {SAMPLES.map((s) => (
              <Link key={s.key} to={`/start?sample=${s.key}`} className="sample-card">
                <div className="sample-thumbs" aria-hidden="true">
                  <img src={`/samples/${s.imgs[0]}`} alt="" loading="lazy" />
                  <img src={`/samples/${s.imgs[1]}`} alt="" loading="lazy" />
                  <span className="sample-ribbon">{t("sampleRibbon")}</span>
                </div>
                <div className="sample-body">
                  <span className="sample-num">SAMPLE {s.num}</span>
                  <h3>{t(s.title)}</h3>
                  <p>{t(s.body)}</p>
                  <span className="sample-cta">
                    {t("sampleTry")} <ArrowRight size={17} />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* ------------------------------------------------- safety panel */}
      <section className="section section-tight">
        <div className="container">
          <div className="safety-panel">
            <div className="safety-copy">
              <p className="eyebrow">{t("landingTrustEyebrow")}</p>
              <h2>{t("safetyTitle")}</h2>
              <p className="lede">{t("safetyLede")}</p>
            </div>
            <ul className="safety-list">
              <li><span className="tick"><Check size={15} /></span><span>{t("safety1")}</span></li>
              <li><span className="tick"><Check size={15} /></span><span>{t("safety2")}</span></li>
              <li><span className="tick"><Check size={15} /></span><span>{t("safety3")}</span></li>
              <li><span className="tick"><Check size={15} /></span><span>{t("safety4")}</span></li>
            </ul>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------------ closing */}
      <section className="section section-tight">
        <div className="container">
          <div className="closing">
            <div className="closing-copy">
              <h2>{t("closingTitle")}</h2>
              <p>{t("closingBody")}</p>
            </div>
            <div className="closing-actions">
              <Link to="/start" className="btn btn-paper btn-lg">
                {t("closingCta")} <ArrowRight size={19} />
              </Link>
              <Link to="/how" className="closing-link">
                {t("navHow")} <ArrowUpRight size={16} />
              </Link>
            </div>
            <span className="closing-mark" aria-hidden="true">24</span>
          </div>
          <p className="closing-helplines">
            <Phone size={15} /> 1930 · <span>cybercrime.gov.in</span> · 112
          </p>
        </div>
      </section>
    </div>
  );
}
