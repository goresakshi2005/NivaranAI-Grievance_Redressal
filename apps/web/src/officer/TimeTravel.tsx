import { useState } from "react";
import { PriorityChip, StatusPill, label } from "../ui/status";
import type { Detail } from "./api";

export type Moment = { status: string | null; priority: string | null; assignee: string | null; escalation_level: number };

const text = (value: unknown) => (typeof value === "string" && value ? value : null);

/** The ticket as it stood right after audit row number `index`, rebuilt from rows the page already has.
 *  Nothing is asked from the server and nothing is changed. */
export function stateAt(ticket: Pick<Detail, "audit" | "status_history" | "escalations">, index: number): Moment {
  const at = ticket.audit[index];
  const until = at ? Date.parse(at.ts) : 0;
  const moment: Moment = { status: null, priority: null, assignee: null, escalation_level: 0 };
  for (const h of ticket.status_history) if (Date.parse(h.ts) <= until) moment.status = h.to_status;
  for (const e of ticket.escalations) if (Date.parse(e.ts) <= until) moment.escalation_level = Math.max(moment.escalation_level, e.level);
  for (const row of ticket.audit.slice(0, index + 1)) {
    const out = row.output ?? {};
    if (row.step === "decide") moment.priority = text(out.priority) ?? moment.priority;
    else if (row.step === "officer:set_priority") moment.priority = text(out.to) ?? moment.priority;
    else if (row.step === "tool:assign_department") moment.assignee = text(out.assignee) ?? moment.assignee;
    else if (row.step === "citizen:dispute") moment.assignee = null; // a dispute ends the old assignment
  }
  return moment;
}

/** A slider over the ticket's history. Returns the chosen position to the parent so the list can dim what came later. */
export default function TimeTravel({ ticket, at, onChange }: { ticket: Detail; at: number; onChange: (index: number) => void }) {
  const last = ticket.audit.length - 1;
  if (last < 1) return null;
  const row = ticket.audit[at];
  const m = stateAt(ticket, at);
  const tiles: [string, React.ReactNode][] = [
    ["Status", m.status ? <StatusPill status={m.status} /> : "not filed yet"],
    ["Priority", m.priority ? <PriorityChip priority={m.priority} /> : "not set yet"],
    ["Assigned to", m.assignee ?? "nobody yet"],
    ["Escalation level", m.escalation_level],
  ];
  return (
    <section className="rounded-xl border border-line p-4 text-sm" data-testid="time-travel">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">Go back in time</h3>
        <p className="text-xs text-faint">{at === last ? "Now" : `Step ${at + 1} of ${last + 1}`} · {new Date(row.ts).toLocaleString("en-IN")}</p>
      </div>
      <input
        type="range" min={0} max={last} step={1} value={at} onChange={(e) => onChange(Number(e.target.value))}
        aria-label="Moment in the ticket's history" aria-valuetext={`${label(row.action)}, ${new Date(row.ts).toLocaleString("en-IN")}`}
        className="mt-3 w-full accent-[var(--brand)]"
      />
      <p className="mt-1 break-words text-muted"><span className="font-medium text-ink">{label(row.action)}:</span> {row.reason}</p>
      <dl className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-4">
        {tiles.map(([name, value]) => (
          <div key={name} className="rounded-lg bg-raised px-3 py-2">
            <dt className="text-xs text-muted">{name}</dt>
            <dd className="mt-0.5 break-words font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
