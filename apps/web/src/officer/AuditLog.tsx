import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review, type AuditRow } from "./api";
import { Chip, label } from "./QueueTable";
import WithToken, { Alert, useRefusal } from "./WithToken";

export const ACTOR_ICON: Record<AuditRow["actor_type"], string> = { AI_SYSTEM: "💻", HUMAN_OFFICER: "👤", CITIZEN: "🙋", SCHEDULER: "⏰" };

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
          <span className="block text-slate-600">Ticket</span>
          <input className="w-36 rounded border border-slate-300 bg-white px-2 py-1" placeholder="NVR-000001" value={filter.ticket_id} onChange={(e) => setFilter({ ...filter, ticket_id: e.target.value.trim().toUpperCase() })} />
        </label>
        <label className="block">
          <span className="block text-slate-600">Who</span>
          <select className="rounded border border-slate-300 bg-white px-2 py-1" value={filter.actor_type} onChange={(e) => setFilter({ ...filter, actor_type: e.target.value })}>
            <option value="">Everyone</option>
            {Object.keys(ACTOR_ICON).map((a) => <option key={a} value={a}>{label(a)}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 pb-1">
          <input type="checkbox" checked={filter.problems === "true"} onChange={(e) => setFilter({ ...filter, problems: e.target.checked ? "true" : "" })} />
          Only blocked or failed actions
        </label>
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data?.length === 0 && <p className="rounded-lg border border-slate-200 bg-white p-6 text-slate-600">Nothing found.</p>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-left">
            <thead className="bg-slate-100 text-slate-700">
              <tr>{["Time", "Who", "Ticket", "Action", "Rule", "Confidence", "Model", "Reason"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.audit_id} className={`border-t border-slate-200 align-top ${/blocked|failed/.test(a.action) ? "bg-red-50" : ""}`}>
                  <td className="whitespace-nowrap px-3 py-2">{new Date(a.ts).toLocaleString("en-IN")}</td>
                  <td className="whitespace-nowrap px-3 py-2">{ACTOR_ICON[a.actor_type]} {label(a.actor_type)}</td>
                  <td className="whitespace-nowrap px-3 py-2">{a.ticket_id ?? "None"}</td>
                  <td className="px-3 py-2">{label(a.action)}</td>
                  <td className="px-3 py-2">{a.rule_id && <Chip>{a.rule_id}</Chip>}</td>
                  <td className="px-3 py-2">{a.confidence !== null && `${Math.round(a.confidence * 100)}%`}</td>
                  <td className="px-3 py-2">{a.model}</td>
                  <td className="min-w-72 break-words px-3 py-2">{a.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
