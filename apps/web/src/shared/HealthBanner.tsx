import { useEffect, useState } from "react";
import { api, type Health } from "./api";

/** Shows a banner when the LLM is not available (spec section 19). `citizenText` replaces the technical wording. */
export default function HealthBanner({ citizenText }: { citizenText?: string }) {
  const [health, setHealth] = useState<Health | null | "loading">("loading");
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);
  if (health === "loading") return null;
  if (!health) return <div className="bg-red-100 text-red-800 text-sm px-4 py-2">API not reachable</div>;
  if (health.llm !== "ok")
    return (
      <div className="bg-amber-100 text-amber-900 text-sm px-4 py-2">
        {citizenText ?? `LLM is ${health.llm}: every ticket will be routed to a human officer (rule R7_LLM_UNAVAILABLE).`}
      </div>
    );
  return null;
}
