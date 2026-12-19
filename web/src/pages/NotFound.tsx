import { Link } from "react-router-dom";
import { useLang } from "../i18n";
import { Alert, ArrowRight } from "../components/Icons";

export default function NotFound() {
  const { t } = useLang();
  return (
    <div className="page">
      <div className="container container-narrow">
        <div className="state-panel state-panel-card">
          <span className="state-icon"><Alert size={26} /></span>
          <p className="notfound-code" aria-hidden="true">404</p>
          <h1>{t("notFoundTitle")}</h1>
          <p>{t("notFoundBody")}</p>
          <div className="state-actions">
            <Link to="/" className="btn btn-primary">
              {t("goHome")} <ArrowRight size={17} />
            </Link>
            <Link to="/start" className="btn btn-secondary">{t("startNewPlan")}</Link>
          </div>
        </div>
      </div>
    </div>
  );
}
