import { useEffect, useState } from "react";
import { api, type Health } from "../shared/api";
import { usePolling } from "../shared/usePolling";
import { Chip, TraceAnchor } from "./QueueTable";
import { Alert } from "./WithToken";

/** The observability link for the judges (spec 13): no login, and nothing here identifies a citizen. */
export default function Traces() {
  const { data, error } = usePolling("traces", api.traces);
  const [langfuse, setLangfuse] = useState<Health["langfuse"] | null>(null);
  useEffect(() => {
    api.health().then((h) => setLangfuse(h.langfuse), () => {});
  }, []);
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-sm text-slate-700">
        Each link opens the public Langfuse trace of one complaint: the agents' steps, the policy rules applied, the past cases found and the
        tools used. Names and contact details are masked. For sensitive or unclassified complaints the text is left out completely.
      </p>
      {langfuse === "disabled" && <p className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">Tracing is off: the Langfuse keys are not set.</p>}
      {langfuse === "error" && <Alert>Langfuse could not be reached or did not accept the keys.</Alert>}
      {error !== null && <Alert>Could not load. Trying again.</Alert>}
      {data?.length === 0 && <p className="rounded-lg border border-slate-200 bg-white p-6 text-slate-600">No traces yet.</p>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-100 text-slate-700">
              <tr>{["Ticket", "Filed", "Route", "Main rule", "Trace"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.map((t) => (
                <tr key={t.ticket_id} className="border-t border-slate-200">
                  <td className="px-3 py-2 font-medium">{t.ticket_id}</td>
                  <td className="px-3 py-2">{new Date(t.created_at).toLocaleString("en-IN")}</td>
                  <td className="px-3 py-2"><Chip className={t.route === "auto" ? "bg-sky-100 text-sky-900" : "bg-violet-100 text-violet-900"}>{t.route.toUpperCase()}</Chip></td>
                  <td className="px-3 py-2"><Chip>{t.primary_rule}</Chip></td>
                  <td className="px-3 py-2"><TraceAnchor url={t.trace_url} label={`Trace of ${t.ticket_id}`} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
