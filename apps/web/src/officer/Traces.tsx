import { useEffect, useState } from "react";
import { api, type Health } from "../shared/api";
import { usePolling } from "../shared/usePolling";
import { DataTable, EmptyState, Notice, TD, TR } from "../ui/kit";
import { RouteChip, RuleChip, TraceAnchor } from "../ui/status";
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
      <p className="max-w-3xl text-sm text-muted">
        Each link opens the public Langfuse trace of one complaint: the agents' steps, the policy rules applied, the past cases found and the
        tools used. Names and contact details are masked. For sensitive or unclassified complaints the text is left out completely.
      </p>
      {langfuse === "disabled" && <Notice tone="warn" role="status">Tracing is off: the Langfuse keys are not set.</Notice>}
      {langfuse === "error" && <Alert>Langfuse could not be reached or did not accept the keys.</Alert>}
      {error !== null && <Alert>Could not load. Trying again.</Alert>}
      {data?.length === 0 && <EmptyState>No traces yet.</EmptyState>}
      {data && data.length > 0 && (
        <DataTable columns={["Ticket", "Filed", "Lane", "Main rule", "Trace"]}>
          {data.map((t) => (
            <tr key={t.ticket_id} className={TR}>
              <td className={`${TD} font-mono font-semibold`}>{t.ticket_id}</td>
              <td className={TD}>{new Date(t.created_at).toLocaleString("en-IN")}</td>
              <td className={TD}><RouteChip route={t.route} /></td>
              <td className={TD}><RuleChip id={t.primary_rule} /></td>
              <td className={TD}><TraceAnchor url={t.trace_url} label={`Trace of ${t.ticket_id}`} /></td>
            </tr>
          ))}
        </DataTable>
      )}
    </div>
  );
}
