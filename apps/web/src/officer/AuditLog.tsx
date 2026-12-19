import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review } from "./api";
import { DataTable, EmptyState, TD, TR } from "../ui/kit";
import { ActorIcon, ACTORS, label, RuleChip } from "../ui/status";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function AuditLog() {
  return <WithToken>{(auth, onRefused) => <Log auth={auth} onRefused={onRefused} />}</WithToken>;
}

/** Everything the AI, officers, citizens and the scheduler did, newest first. */
function Log({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [filter, setFilter] = useState({ ticket_id: "", actor_type: "", problems: "", limit: "200" });
  const { data, error } = usePolling(`audit:${JSON.stringify(filter)}`, () => review.audit(auth, filter));
  const refused = useRefusal(error, onRefused);
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-end gap-4">
        <label className="block">
          <span className="block text-xs font-medium text-muted">Ticket</span>
          <input className="mt-1 w-36 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 font-mono placeholder:text-faint" placeholder="NVR-000001" value={filter.ticket_id} onChange={(e) => setFilter({ ...filter, ticket_id: e.target.value.trim().toUpperCase() })} />
        </label>
        <label className="block">
          <span className="block text-xs font-medium text-muted">Who</span>
          <select className="mt-1 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5" value={filter.actor_type} onChange={(e) => setFilter({ ...filter, actor_type: e.target.value })}>
            <option value="">Everyone</option>
            {ACTORS.map((a) => <option key={a} value={a}>{label(a)}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 pb-1.5">
          <input type="checkbox" className="size-4 accent-[var(--brand)]" checked={filter.problems === "true"} onChange={(e) => setFilter({ ...filter, problems: e.target.checked ? "true" : "" })} />
          Only blocked or failed actions
        </label>
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data?.length === 0 && <EmptyState>Nothing found.</EmptyState>}
      {data && data.length > 0 && (
        <DataTable columns={["Time", "Who", "Ticket", "Action", "Rule", "Confidence", "Model", "Reason"]}>
          {data.map((a) => (
            <tr key={a.audit_id} className={`${TR} ${/blocked|failed/.test(a.action) ? "bg-danger-soft/50" : ""}`}>
              <td className={`${TD} whitespace-nowrap text-muted`}>{new Date(a.ts).toLocaleString("en-IN")}</td>
              <td className={`${TD} whitespace-nowrap`}><ActorIcon actor={a.actor_type} /> {label(a.actor_type)}</td>
              <td className={`${TD} whitespace-nowrap font-mono`}>{a.ticket_id ?? "None"}</td>
              <td className={TD}>{label(a.action)}</td>
              <td className={TD}>{a.rule_id && <RuleChip id={a.rule_id} />}</td>
              <td className={`${TD} tabular-nums`}>{a.confidence !== null && `${Math.round(a.confidence * 100)}%`}</td>
              <td className={`${TD} text-muted`}>{a.model}</td>
              <td className={`${TD} min-w-72 break-words`}>{a.reason}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </div>
  );
}
