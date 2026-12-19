import { Link } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { Stat } from "../ui/charts";
import { CARD, DataTable, TD, TR } from "../ui/kit";
import { RiskChip, StatusPill } from "../ui/status";
import { review, type Overview as Data } from "./api";
import InsightList from "./Insights";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Overview() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

/** Where things stand right now: six counts, what the system noticed, and the tickets closest to their deadline. */
function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error, refresh } = usePolling("overview", () => review.overview(auth));
  const refused = useRefusal(error, onRefused);
  const dismiss = (id: number) => void review.dismissInsight(auth, id).then(refresh, refresh);
  return (
    <div className="space-y-5">
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data && <View data={data} onDismiss={dismiss} />}
    </div>
  );
}

export function View({ data, onDismiss }: { data: Data; onDismiss: (id: number) => void }) {
  const t = data.tiles;
  const tiles: [string, number, string, string, ("danger" | "warn")?][] = [
    ["New today", t.new_today, "filed since midnight", "/officer/queue"],
    ["Open", t.open, "not closed or rejected", "/officer/queue"],
    ["Waiting for an officer", t.waiting_for_officer, "in the human lane, undecided", "/officer/queue", t.waiting_for_officer ? "warn" : undefined],
    ["High delay risk", t.high_risk, "likely to miss the deadline", "/officer/sla", t.high_risk ? "warn" : undefined],
    ["Overdue", t.overdue, "deadline already passed", "/officer/sla", t.overdue ? "danger" : undefined],
    ["Unanswered resolutions", t.awaiting_confirmation, "reminded, still no reply", "/officer/sla"],
  ];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" data-testid="tiles">
        {tiles.map(([label, value, note, to, tone]) => (
          <Link key={label} to={to} className="rounded-xl transition-shadow hover:shadow-pop">
            <Stat label={label} value={value} note={note} tone={tone} />
          </Link>
        ))}
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <section className={`${CARD} p-4`}>
          <h2 className="text-base font-semibold">Worth a look</h2>
          <p className="mb-3 text-sm text-muted">Made by counting, not by the AI. Nothing here changed a ticket.</p>
          <InsightList items={data.insights} onDismiss={onDismiss} />
        </section>
        <section className={`${CARD} p-4`}>
          <h2 className="text-base font-semibold">Closest to their deadline</h2>
          <p className="mb-3 text-sm text-muted">
            The five open tickets with the highest delay risk. The full list is on the <Link className="underline underline-offset-2" to="/officer/sla">SLA board</Link>.
          </p>
          {data.at_risk.length === 0 ? (
            <p className="text-sm text-muted">No open tickets.</p>
          ) : (
            <DataTable columns={["Ticket", "Department", "Status", "Risk"]}>
              {data.at_risk.map((r) => (
                <tr key={r.ticket_id} className={TR}>
                  <td className={`${TD} font-mono font-semibold`}>{r.ticket_id}</td>
                  <td className={TD}>{r.department ?? "None yet"}</td>
                  <td className={TD}><StatusPill status={r.status} /></td>
                  <td className={`${TD} whitespace-nowrap`}><RiskChip label={r.risk_label} level={r.escalation_level} /> <span className="tabular-nums">{r.risk_score.toFixed(2)}</span></td>
                </tr>
              ))}
            </DataTable>
          )}
        </section>
      </div>
    </>
  );
}
