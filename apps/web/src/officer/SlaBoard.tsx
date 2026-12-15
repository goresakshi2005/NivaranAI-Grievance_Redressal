import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review, type Board } from "./api";
import { label, RiskChip } from "./QueueTable";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function SlaBoard() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

const percent = (share: number) => `${Math.round(share * 100)}%`;
const place = (t: { locality: string | null; taluka: string | null }) => [t.locality, t.taluka].filter(Boolean).join(", ") || "Unknown";
const card = "rounded-lg border border-slate-200 bg-white p-4 text-sm";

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
        <button data-testid="run-predictor" className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white disabled:bg-slate-300" disabled={busy} onClick={() => void predict()}>
          Run predictor now
        </button>
        {message && <p role="status" className="text-sm">{message}</p>}
      </div>
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data && <View data={data} busy={busy} onRaise={(id) => void raiseCase(id)} />}
    </div>
  );
}

export function View({ data, busy, onRaise }: { data: Board; busy: boolean; onRaise: (id: string) => void }) {
  return (
    <>
      <p className="max-w-3xl text-sm text-slate-700">
        Risk is estimated from demo history, not a verified fact. A ticket escalates when its risk reaches {data.escalates_at.risk_score.toFixed(2)} and{" "}
        {percent(data.escalates_at.sla_used)} of its allowed time has passed, and again when it becomes overdue.
      </p>
      <section className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-100 text-slate-700">
            <tr>{["Ticket", "Category", "Department", "Place", "Status", "Due", "Time used", "Risk"].map((h) => <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {data.tickets.length === 0 && <tr><td className="px-3 py-4 text-slate-600" colSpan={8}>No open tickets.</td></tr>}
            {data.tickets.map((t) => (
              <tr key={t.ticket_id} className="border-t border-slate-200">
                <td className="whitespace-nowrap px-3 py-2 font-medium">{t.ticket_id}</td>
                <td className="px-3 py-2">{t.category ?? "Not classified"}</td>
                <td className="px-3 py-2">{t.department ?? "None"}</td>
                <td className="px-3 py-2">{place(t)}</td>
                <td className="whitespace-nowrap px-3 py-2">{label(t.status)}</td>
                <td className="whitespace-nowrap px-3 py-2">{t.due_at ? new Date(t.due_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "None"}</td>
                <td className={`whitespace-nowrap px-3 py-2 ${t.overdue ? "font-semibold text-red-800" : ""}`}>{t.overdue ? `Overdue (${percent(t.sla_used)})` : percent(t.sla_used)}</td>
                <td className="whitespace-nowrap px-3 py-2"><RiskChip label={t.risk_label} level={t.escalation_level} /> {t.risk_score.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className={card}>
          <h2 className="text-base font-semibold">Repeated problems</h2>
          <p className="text-slate-600">{data.hotspot_rule.count} or more complaints of one kind in one place within {data.hotspot_rule.days} days.</p>
          {data.hotspots.length === 0 && <p className="mt-3">None right now.</p>}
          <ul className="mt-3 space-y-3">
            {data.hotspots.map((h) => (
              <li key={`${h.category_id}:${h.newest_ticket_id}`} className="rounded bg-slate-50 p-3">
                <p><strong>{h.category}</strong>, {place(h)}: {h.count} complaints</p>
                <p className="break-words text-slate-600">{h.ticket_ids.join(", ")}</p>
                {h.coordination_case ? (
                  <p className="mt-2">Coordination case open: {h.coordination_case}</p>
                ) : h.sensitive ? (
                  <p className="mt-2">Sensitive complaints are handled one by one.</p>
                ) : (
                  <button className="mt-2 rounded-lg border border-slate-300 bg-white px-3 py-1 font-medium disabled:opacity-50" disabled={busy} onClick={() => onRaise(h.newest_ticket_id)}>
                    Raise coordination case
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section className={card}>
          <h2 className="text-base font-semibold">Where work is piling up</h2>
          <table className="mt-3 w-full text-left">
            <thead className="text-slate-600">
              <tr>{["Department", "Open", "High risk", "Overdue", "Waiting for an officer"].map((h) => <th key={h} className="pb-1 pr-3 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.departments.map((d) => (
                <tr key={d.department} className="border-t border-slate-100">
                  <td className="py-1 pr-3">{d.department}</td><td>{d.open}</td><td>{d.high_risk}</td><td>{d.overdue}</td><td>{d.waiting_for_officer}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3 className="mt-4 font-medium">Categories that most often ran late in the demo history</h3>
          <ul className="mt-1 text-slate-700">
            {data.slowest_categories.map((c) => <li key={c.category}>{c.category}: {percent(c.past_breach_rate)}</li>)}
          </ul>
        </section>
      </div>
    </>
  );
}
