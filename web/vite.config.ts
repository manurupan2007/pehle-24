import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local dev: run `server/local_server.py` (port 8787) and `npm run dev` (port 5173).
// The app calls `${API_BASE}/health`, `${API_BASE}/cases`, ...
// In dev API_BASE is `/api`, which this proxy forwards to the local server.
// In production the app and API share one Vercel origin, so `/api` works as-is.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8787",
        changeOrigin: false,
      },
    },
  },
  build: {
    target: "es2022",
    sourcemap: false,
  },
});
