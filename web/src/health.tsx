import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type Health } from "./api";

const HealthContext = createContext<Health | null>(null);

export function HealthProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    let alive = true;
    api
      .health()
      .then((h) => {
        if (alive) setHealth(h);
      })
      .catch(() => {
        if (alive) setHealth(null);
      });
    return () => {
      alive = false;
    };
  }, []);
  return <HealthContext.Provider value={health}>{children}</HealthContext.Provider>;
}

/** null until loaded (or if the health check failed). */
export function useHealth(): Health | null {
  return useContext(HealthContext);
}
