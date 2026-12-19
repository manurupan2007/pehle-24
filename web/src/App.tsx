import { useEffect } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import { LangProvider } from "./i18n";
import { HealthProvider } from "./health";
import { Footer, Header } from "./components/Shell";
import Landing from "./pages/Landing";
import Start from "./pages/Start";
import CaseDashboard from "./pages/CaseDashboard";
import Pack from "./pages/Pack";
import How from "./pages/How";
import NotFound from "./pages/NotFound";

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <LangProvider>
      <HealthProvider>
        <BrowserRouter>
          <ScrollToTop />
          <div className="app-shell">
            <a className="skip-link" href="#main">
              Skip to content
            </a>
            <Header />
            <main id="main" className="main">
              <Routes>
                <Route path="/" element={<Landing />} />
                <Route path="/start" element={<Start />} />
                <Route path="/case/:caseId" element={<CaseDashboard />} />
                <Route path="/case/:caseId/pack" element={<Pack />} />
                <Route path="/how" element={<How />} />
                <Route path="*" element={<NotFound />} />
              </Routes>
            </main>
            <Footer />
          </div>
        </BrowserRouter>
      </HealthProvider>
    </LangProvider>
  );
}
