import { useCallback, useEffect, useState } from "react";
import { api } from "../shared/api";
import { ChartCard, percent, RankedBars, Stat, type Ranked } from "../ui/charts";
import VolumeChart from "../ui/VolumeChart";
import { Button, CARD, DataTable, Skeleton, TD, TR } from "../ui/kit";
import { review, type Analytics as Data } from "./api";
import WithToken, { Alert, useRefusal } from "./WithToken";

const RANGES: [string, string][] = [["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last 12 months"]];
const TOP = 8;

export default function Analytics() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [days, setDays] = useState("30");
  const [department, setDepartment] = useState("");
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<unknown>(null);
  const refused = useRefusal(error, onRefused);

  const load = useCallback(() => {
    review.analytics(auth, days, department).then((d) => {
      setData(d);
      setError(null);
    }, setError);
  }, [auth, days, department]);
  useEffect(load, [load]);
  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => ({ id: String(d.department_id), name: String(d.department_name) }))), () => {});
  }, []);

  const select = "mt-1 block rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink";
  return (
    <div className="space-y-5">
      {/* One row of filters above everything they change. */}
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium text-muted">
          Period
          <select data-testid="range" className={select} value={days} onChange={(e) => setDays(e.target.value)}>
            {RANGES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium text-muted">
          Department
          <select data-testid="department" className={`${select} max-w-64`} value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>
            {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
        <Button onClick={load}>Refresh</Button>
      </div>
      {error !== null && !refused && <Alert>The figures could not be loaded.</Alert>}
      {!data && error === null && <Skeleton rows={6} />}
      {data && <View data={data} />}
    </div>
  );
}

/** Folds the tail into one row, so the chart never grows past what can be read. */
export function topRows(rows: { name: string; count: number }[], top = TOP): Ranked[] {
  const shown: Ranked[] = rows.slice(0, top).map((r) => ({ name: r.name, value: r.count }));
  const rest = rows.slice(top);
  if (rest.length) shown.push({ name: `Other (${rest.length} kinds)`, value: rest.reduce((sum, r) => sum + r.count, 0) });
  return shown;
}

export function View({ data }: { data: Data }) {
  const { totals, rates } = data;
  const of = (n: number, what: string) => `from ${n} ${what}`;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" data-testid="analytics-tiles">
        <Stat label="Received" value={totals.received} note={`${totals.open} open, ${totals.closed} closed, ${totals.rejected} rejected`} />
        <Stat label="Typical days to close" value={rates.median_resolve_days === null ? "–" : rates.median_resolve_days.toFixed(1)} note={of(rates.closed_n, "closed")} />
        <Stat label="Resolved on time" value={percent(rates.sla_compliance)} note={of(rates.sla_n, "with a resolution and a deadline")} />
        <Stat label="Automatic lane" value={percent(rates.ai_lane_share)} note={of(rates.decided_n, "received")} />
        <Stat label="Reopened after a fix" value={percent(rates.reopen_rate)} note={of(rates.reached_fix_n, "that reached a fix")} />
      </div>
      <ChartCard
        title="Complaints per day"
        note="By the lane each one took. Days are counted in India Standard Time."
        table={{ columns: ["Day", "Automatic lane", "With an officer"], rows: data.volume.filter((d) => d.auto + d.human > 0).map((d) => [d.day, d.auto, d.human]) }}
      >
        <VolumeChart data={data.volume} />
      </ChartCard>
      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard title="By kind of problem" note="Protected categories are counted together and never listed one by one.">
          <RankedBars rows={topRows(data.by_category)} unit="complaints" />
        </ChartCard>
        <ChartCard title="By department" note="Complaints received in this period.">
          <RankedBars rows={data.by_department.map((d) => ({ name: d.name, value: d.received, hint: `${d.open} open` }))} unit="complaints" />
        </ChartCard>
      </div>
      <section className={`${CARD} p-4`}>
        <h2 className="text-base font-semibold">Where work is stuck</h2>
        <p className="mb-3 text-sm text-muted">Open complaints of this period by department: how many are past their deadline, and how old the typical one is.</p>
        <DataTable columns={["Department", "Open", "Overdue", "Share overdue", "Typical age (days)"]}>
          {data.by_department.filter((d) => d.open > 0).map((d) => (
            <tr key={d.name} className={`${TR} tabular-nums`}>
              <td className={TD}>{d.name}</td>
              <td className={TD}>{d.open}</td>
              <td className={`${TD} ${d.overdue ? "font-semibold text-danger-text" : ""}`}>{d.overdue}</td>
              <td className={TD}>{percent(d.breach_share)}</td>
              <td className={TD}>{d.median_age_days?.toFixed(1) ?? "–"}</td>
            </tr>
          ))}
        </DataTable>
      </section>
      <ChartCard title="Open work by assignee" note="The duty officers named in the category master.">
        <RankedBars rows={data.by_assignee.map((a) => ({ name: a.assignee, value: a.open }))} unit="open complaints" />
      </ChartCard>
    </>
  );
}
