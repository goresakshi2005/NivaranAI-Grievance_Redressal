import { DataTable, EmptyState, Badge, TD, TR } from "../ui/kit";
import { ConfidenceMeter, label, PriorityChip, RiskChip, RouteChip, RuleChip, StatusPill, TraceAnchor } from "../ui/status";
import type { Packet } from "./api";

function age(created: string): string {
  const hours = (Date.now() - new Date(created).getTime()) / 3_600_000;
  return hours < 1 ? "just now" : hours < 48 ? `${Math.floor(hours)} h ago` : `${Math.floor(hours / 24)} days ago`;
}

type Props = { tickets: Packet[]; selected: string | null; onSelect: (id: string) => void };

const COLUMNS = ["Ticket", "Priority", "Category", "Department", "Confidence", "Lane, rule", "Status", "Due, risk", "Trace"];

/** Rows arrive already sorted by the API (highest priority first). */
export default function QueueTable({ tickets, selected, onSelect }: Props) {
  if (!tickets.length) return <EmptyState>No open tickets.</EmptyState>;
  return (
    <DataTable columns={COLUMNS}>
      {tickets.map((p) => (
        <tr key={p.ticket_id} className={`${TR} transition-colors ${selected === p.ticket_id ? "bg-brand-soft" : "hover:bg-raised"}`}>
          <td className={TD}>
            <button className="whitespace-nowrap font-mono font-semibold text-brand-text underline underline-offset-2 hover:no-underline" onClick={() => onSelect(p.ticket_id)}>
              {p.ticket_id}
            </button>
            <span className="block whitespace-nowrap text-xs text-faint">
              {age(p.created_at)} · {p.summary.startsWith("[Not processed") ? "mood not assessed" : p.sentiment}
            </span>
          </td>
          <td className={TD}><PriorityChip priority={p.priority_label} score={p.priority_score} /></td>
          <td className={TD}>
            {p.category ? p.category.subcategory : <span className="text-faint">Not classified</span>}
            <span className="block text-xs text-faint">{[p.locality, p.taluka].filter(Boolean).join(", ") || "Place unknown"}</span>
          </td>
          <td className={TD}>{p.department?.name ?? <span className="text-faint">None</span>}</td>
          <td className={`${TD} whitespace-nowrap`}><ConfidenceMeter value={p.confidence} /></td>
          <td className={TD}>
            <span className="inline-flex flex-wrap gap-1">
              <RouteChip route={p.route} />
              <RuleChip id={p.gate_rule_ids[0]} title={p.gate_reason_text} />
            </span>
          </td>
          <td className={`${TD} whitespace-nowrap`}>
            <StatusPill status={p.status} />
            {p.repeat_of && <span className="mt-1 block"><Badge tone="orange" title={`The same problem was closed as ${p.repeat_of}`}>reported again</Badge></span>}
            {p.out_of_scope_suspected && !p.category && <span className="mt-1 block"><Badge tone="warn" title="The AI found no category that fits">maybe out of scope</Badge></span>}
            {p.incident && p.incident.count > 1 && <span className="mt-1 block"><Badge tone="info" title={p.incident.title}>{p.incident.count} tickets, one incident</Badge></span>}
          </td>
          <td className={`${TD} whitespace-nowrap`}>
            {p.sla.due_at ? new Date(p.sla.due_at).toLocaleDateString("en-IN") : <span className="text-faint">No due date</span>}
            <span className="mt-1 block"><RiskChip label={p.sla.risk_label} level={p.sla.escalation_level} /></span>
          </td>
          <td className={TD}>{p.trace_url ? <TraceAnchor url={p.trace_url} label={`Trace of ${p.ticket_id}`} /> : <span className="text-faint">None</span>}</td>
        </tr>
      ))}
    </DataTable>
  );
}
