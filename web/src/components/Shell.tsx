import { Link, NavLink } from "react-router-dom";
import { useLang } from "../i18n";

export const OFFICIAL_SOURCES = [
  { short: "I4C FAQ", url: "https://i4c.mha.gov.in/FAQ.aspx" },
  { short: "I4C NCRP", url: "https://i4c.mha.gov.in/ncrp.aspx" },
  {
    short: "RBI circular (6 Jul 2017)",
    url: "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11040&Mode=0",
  },
  { short: "cybercrime.gov.in", url: "https://www.cybercrime.gov.in/" },
] as const;

export function Seal({ small = false }: { small?: boolean }) {
  return (
    <span className={small ? "seal seal-sm" : "seal"} aria-hidden="true">
      24
    </span>
  );
}

export function Header() {
  const { lang, setLang, t } = useLang();
  return (
    <header className="site-header">
      <div className="container header-row">
        <Link to="/" className="brand" aria-label={`${t("brandName")} — ${t("backHome")}`}>
          <Seal />
          <span className="brand-text">
            <span className="brand-name">{t("brandName")}</span>
            <span className="brand-tag">{t("brandTagline")}</span>
          </span>
        </Link>
        <nav className="site-nav" aria-label="Primary">
          <NavLink to="/start" className={({ isActive }) => `nav-link nav-link-start${isActive ? " is-active" : ""}`}>
            {t("navStart")}
          </NavLink>
          <NavLink to="/how" className={({ isActive }) => `nav-link nav-link-how${isActive ? " is-active" : ""}`}>
            {t("navHow")}
          </NavLink>
          <div className="lang-toggle" role="group" aria-label={t("langLabel")}>
            <button
              type="button"
              className={lang === "en" ? "is-active" : ""}
              aria-pressed={lang === "en"}
              onClick={() => setLang("en")}
              lang="en"
            >
              EN
            </button>
            <button
              type="button"
              className={lang === "hi" ? "is-active" : ""}
              aria-pressed={lang === "hi"}
              onClick={() => setLang("hi")}
              lang="hi"
            >
              हिं
            </button>
          </div>
        </nav>
      </div>
    </header>
  );
}

export function Footer() {
  const { t } = useLang();
  return (
    <footer className="site-footer">
      <div className="container footer-grid">
        <div className="footer-brand">
          <Link to="/" className="brand brand-footer" aria-label={t("brandName")}>
            <Seal small />
            <span className="brand-name">{t("brandName")}</span>
          </Link>
          <p>{t("footerDisclaimer")}</p>
          <p className="footer-emergency">{t("emergencyShort")}</p>
        </div>
        <div className="footer-links">
          <h2>{t("footerSourcesLabel")}</h2>
          <ul>
            {OFFICIAL_SOURCES.map((s) => (
              <li key={s.short}>
                <a href={s.url} target="_blank" rel="noopener noreferrer">
                  {s.short} <span className="sr-only">(opens in a new tab)</span>↗
                </a>
              </li>
            ))}
          </ul>
          <div className="footer-nav">
            <Link to="/how">{t("footerHow")}</Link>
            <Link to="/start">{t("footerStart")}</Link>
          </div>
          <p className="footer-meta">{t("footerBuilt")}</p>
        </div>
      </div>
      <div className="container footer-bottom">{t("footerPrivacy")}</div>
    </footer>
  );
}
