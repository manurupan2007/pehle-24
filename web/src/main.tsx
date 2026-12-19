import { createRoot } from "react-dom/client";
import App from "./App";

// Fonts are bundled locally (no external CDN); works offline once cached.
import "@fontsource-variable/fraunces/index.css";
import "@fontsource-variable/fraunces/full-italic.css";
import "@fontsource-variable/inter/index.css";
import "@fontsource/noto-sans-devanagari/400.css";
import "@fontsource/noto-sans-devanagari/500.css";
import "@fontsource/noto-sans-devanagari/600.css";
import "@fontsource/noto-sans-devanagari/700.css";
import "@fontsource/noto-serif-devanagari/500.css";
import "@fontsource/noto-serif-devanagari/600.css";
import "@fontsource/noto-serif-devanagari/700.css";
import "./styles.css";
import "./styles-app.css";

createRoot(document.getElementById("root")!).render(<App />);

// Register the service worker in production builds (best effort, never blocks the app).
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* PWA installability is a bonus, not a requirement */
    });
  });
}
