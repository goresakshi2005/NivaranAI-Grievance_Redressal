import type { Packet, RiskLabel } from "./api";

export const PRIORITY: Record<Packet["priority_label"], string> = {
  CRITICAL: "bg-red-700 text-white",
  HIGH: "bg-orange-200 text-orange-950",
  MEDIUM: "bg-amber-100 text-amber-900",
  LOW: "bg-slate-200 text-slate-800",
};

export function Chip({ children, className = "bg-slate-200 text-slate-800", title }: { children: React.ReactNode; className?: string; title?: string }) {
  return (
    <span title={title} className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${className}`}>
      {children}
    </span>
  );
}

const RISK: Record<RiskLabel, string> = { HIGH: "bg-orange-200 text-orange-950", MEDIUM: "bg-amber-100 text-amber-900", LOW: "bg-slate-200 text-slate-800" };

export function RiskChip({ label: risk, level }: { label: RiskLabel | null; level: number }) {
  return (
    <span className="inline-flex gap-1">
      {risk ? <Chip className={RISK[risk]} title="Estimated from demo history">{risk}</Chip> : "Not checked yet"}
      {level > 0 && <Chip className="bg-red-700 text-white">Escalated, level {level}</Chip>}
    </span>
  );
}

export function TraceAnchor({ url, label: name }: { url: string; label: string }) {
  return <a className="text-teal-800 underline" href={url} target="_blank" rel="noreferrer" aria-label={name}>Open</a>;
}

function age(created: string): string {
  const hours = (Date.now() - new Date(created).getTime()) / 3_600_000;
  return hours < 1 ? "just now" : hours < 48 ? `${Math.floor(hours)} h ago` : `${Math.floor(hours / 24)} days ago`;
}

export const label = (code: string) => code.toLowerCase().replaceAll("_", " ");

type Props = { tickets: Packet[]; selected: string | null; onSelect: (id: string) => void };

/** Rows arrive already sorted by the API (highest priority first). */
export default function QueueTable({ tickets, selected, onSelect }: Props) {
  if (!tickets.length) return <p className="rounded-lg border border-slate-200 bg-white p-6 text-slate-600">No open tickets.</p>;
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-100 text-slate-700">
          <tr>
            {["Ticket", "Filed", "Priority", "Mood", "Category", "Proposed department", "Place", "AI confidence", "Route", "Main rule", "Incident", "Status", "Due", "Delay risk", "Trace"].map((h) => (
              <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tickets.map((p) => (
            <tr key={p.ticket_id} className={`border-t border-slate-200 ${selected === p.ticket_id ? "bg-teal-50" : ""}`}>
              <td className="px-3 py-2">
                <button className="whitespace-nowrap font-medium text-teal-800 underline" onClick={() => onSelect(p.ticket_id)}>{p.ticket_id}</button>
              </td>
              <td className="whitespace-nowrap px-3 py-2">{age(p.created_at)}</td>
              <td className="px-3 py-2"><Chip className={PRIORITY[p.priority_label]} title={`Score ${p.priority_score}`}>{p.priority_label}</Chip></td>
              <td className="px-3 py-2">{p.summary.startsWith("[Not processed") ? "Not assessed" : p.sentiment}</td>
              <td className="px-3 py-2">{p.category ? p.category.subcategory : "Not classified"}</td>
              <td className="px-3 py-2">{p.department?.name ?? "None"}</td>
              <td className="px-3 py-2">{[p.locality, p.taluka].filter(Boolean).join(", ") || "Unknown"}</td>
              <td className="px-3 py-2">{p.confidence === null ? "None" : `${Math.round(p.confidence * 100)}%`}</td>
              <td className="px-3 py-2"><Chip className={p.route === "auto" ? "bg-sky-100 text-sky-900" : "bg-violet-100 text-violet-900"}>{p.route.toUpperCase()}</Chip></td>
              <td className="px-3 py-2"><Chip title={p.gate_reason_text}>{p.gate_rule_ids[0]}</Chip></td>
              <td className="px-3 py-2">{p.incident && p.incident.count > 1 ? <Chip className="bg-sky-100 text-sky-900" title={p.incident.title}>{p.incident.count} tickets</Chip> : "None"}</td>
              <td className="whitespace-nowrap px-3 py-2">{label(p.status)}</td>
              <td className="whitespace-nowrap px-3 py-2">{p.sla.due_at ? new Date(p.sla.due_at).toLocaleDateString("en-IN") : "None"}</td>
              <td className="whitespace-nowrap px-3 py-2"><RiskChip label={p.sla.risk_label} level={p.sla.escalation_level} /></td>
              <td className="px-3 py-2">{p.trace_url ? <TraceAnchor url={p.trace_url} label={`Trace of ${p.ticket_id}`} /> : "None"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
