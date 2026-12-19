import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review, type Board } from "./api";
import { Badge, Button, CARD, DataTable, TD, TR } from "../ui/kit";
import { RiskChip, StatusPill } from "../ui/status";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function SlaBoard() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

const percent = (share: number) => `${Math.round(share * 100)}%`;
const place = (t: { locality: string | null; taluka: string | null }) => [t.locality, t.taluka].filter(Boolean).join(", ") || "Unknown";
const card = `${CARD} p-4 text-sm`;

/** Which tickets are about to run late, where problems repeat and where work piles up (spec 8.7, 12.2). */
function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error, refresh } = usePolling("sla", () => review.board(auth));
  const refused = useRefusal(error, onRefused);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function run(task: () => Promise<string>) {
    setBusy(true);
    try {
      setMessage(await task());
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The action failed.");
    }
    await refresh();
    setBusy(false);
  }

  const predict = () =>
    run(async () => {
      const r = await review.runPredictor(auth);
      return `Checked ${r.evaluated} open tickets. ${r.escalated.length ? `Escalated: ${r.escalated.join(", ")}.` : "Nothing new to escalate."}`;
    });
  const raiseCase = (id: string) => run(async () => `Opened coordination case ${(await review.coordinationCase(auth, id)).ticket_id}.`);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <Button data-testid="run-predictor" variant="primary" busy={busy} disabled={busy} onClick={() => void predict()}>
          Run predictor now
        </Button>
        {message && <p role="status" className="text-sm">{message}</p>}
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data && <View data={data} busy={busy} onRaise={(id) => void raiseCase(id)} />}
    </div>
  );
}

/** The share of the allowed time that has passed, as a bar that turns red once the deadline is behind. */
function TimeUsed({ share, overdue }: { share: number; overdue: boolean }) {
  const colour = overdue ? "bg-danger" : share >= 0.75 ? "bg-warn-text" : "bg-brand";
  return (
    <span className={`inline-flex items-center gap-2 ${overdue ? "font-semibold text-danger-text" : ""}`}>
      <span className="h-1.5 w-16 overflow-hidden rounded-full bg-raised" aria-hidden>
        <span className={`block h-full rounded-full ${colour}`} style={{ width: `${Math.min(100, Math.round(share * 100))}%` }} />
      </span>
      {overdue ? `Overdue (${percent(share)})` : percent(share)}
    </span>
  );
}

export function View({ data, busy, onRaise }: { data: Board; busy: boolean; onRaise: (id: string) => void }) {
  return (
    <>
      <p className="max-w-3xl text-sm text-muted">
        Risk is estimated from demo history, not a verified fact. A ticket escalates when its risk reaches {data.escalates_at.risk_score.toFixed(2)} and{" "}
        {percent(data.escalates_at.sla_used)} of its allowed time has passed, and again when it becomes overdue.
      </p>
      <DataTable columns={["Ticket", "Category", "Department", "Place", "Status", "Due", "Time used", "Risk"]}>
        {data.tickets.length === 0 && <tr><td className="px-3 py-6 text-center text-muted" colSpan={8}>No open tickets.</td></tr>}
        {data.tickets.map((t) => (
          <tr key={t.ticket_id} className={TR}>
            <td className={`${TD} whitespace-nowrap font-mono font-semibold`}>{t.ticket_id}</td>
            <td className={TD}>{t.category ?? "Not classified"}</td>
            <td className={TD}>{t.department ?? "None"}</td>
            <td className={TD}>{place(t)}</td>
            <td className={`${TD} whitespace-nowrap`}><StatusPill status={t.status} /></td>
            <td className={`${TD} whitespace-nowrap`}>{t.due_at ? new Date(t.due_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "None"}</td>
            <td className={`${TD} whitespace-nowrap`}><TimeUsed share={t.sla_used} overdue={t.overdue} /></td>
            <td className={`${TD} whitespace-nowrap`}><RiskChip label={t.risk_label} level={t.escalation_level} /> <span className="tabular-nums">{t.risk_score.toFixed(2)}</span></td>
          </tr>
        ))}
      </DataTable>
      {data.awaiting_confirmation.length > 0 && (
        <section className={card} data-testid="awaiting-confirmation">
          <h2 className="text-base font-semibold">Resolved, but the citizen has not answered</h2>
          <p className="text-muted">
            Reminded after {data.confirm_reminder_days} days, still silent after {2 * data.confirm_reminder_days}. Nothing closes by itself:
            open the ticket in the review queue (status "resolved pending confirmation") to close it with a note.
          </p>
          <ul className="mt-3 space-y-1.5">
            {data.awaiting_confirmation.map((w) => (
              <li key={w.ticket_id} className="flex flex-wrap items-baseline gap-x-3">
                <span className="font-mono font-semibold">{w.ticket_id}</span>
                <span>{w.department ?? "No department"}</span>
                <span className="text-muted">waiting {w.days_waiting.toFixed(0)} days, reminded {new Date(w.reminded_at).toLocaleDateString("en-IN")}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className={card}>
          <h2 className="text-base font-semibold">Repeated problems</h2>
          <p className="text-muted">{data.hotspot_rule.count} or more complaints of one kind in one place within {data.hotspot_rule.days} days.</p>
          {data.hotspots.length === 0 && <p className="mt-3">None right now.</p>}
          <ul className="mt-3 space-y-3">
            {data.hotspots.map((h) => (
              <li key={`${h.category_id}:${h.newest_ticket_id}`} className="rounded-lg bg-raised p-3">
                <p><strong>{h.category}</strong>, {place(h)}: {h.count} complaints</p>
                <p className="break-words font-mono text-xs text-muted">{h.ticket_ids.join(", ")}</p>
                {h.coordination_case ? (
                  <p className="mt-2">Coordination case open: {h.coordination_case}</p>
                ) : h.sensitive ? (
                  <p className="mt-2">Sensitive complaints are handled one by one.</p>
                ) : (
                  <Button size="sm" className="mt-2" disabled={busy} onClick={() => onRaise(h.newest_ticket_id)}>
                    Raise coordination case
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section className={card}>
          <h2 className="text-base font-semibold">Where work is piling up</h2>
          <table className="mt-3 w-full text-left">
            <thead className="text-xs uppercase tracking-wide text-muted">
              <tr>{["Department", "Open", "Load", "High risk", "Overdue", "Waiting for an officer"].map((h) => <th key={h} scope="col" className="pb-2 pr-3 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.departments.map((d) => (
                <tr key={d.department} className="border-t border-line tabular-nums">
                  <td className="py-1.5 pr-3">{d.department}</td><td>{d.open}</td>
                  <td title="Open tickets against the average department. Above 1.0 raises the delay risk of its tickets.">{d.load > 1 ? <Badge tone="orange">{d.load.toFixed(1)}×</Badge> : `${d.load.toFixed(1)}×`}</td>
                  <td>{d.high_risk}</td><td>{d.overdue}</td><td>{d.waiting_for_officer}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3 className="mt-4 font-medium">Categories that most often ran late in the demo history</h3>
          <ul className="mt-1 text-muted">
            {data.slowest_categories.map((c) => <li key={c.category}>{c.category}: {percent(c.past_breach_rate)}</li>)}
          </ul>
        </section>
      </div>
    </>
  );
}
