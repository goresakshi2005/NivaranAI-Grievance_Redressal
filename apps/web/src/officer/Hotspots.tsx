import { useState } from "react";
import { Link } from "react-router-dom";
import { usePolling } from "../shared/usePolling";
import { heatStep } from "../ui/charts";
import { Button, CARD } from "../ui/kit";
import { review, type HeatGrid } from "./api";
import InsightList from "./Insights";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Hotspots() {
  return <WithToken>{(auth, onRefused) => <Content auth={auth} onRefused={onRefused} />}</WithToken>;
}

function Content({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const grid = usePolling("heatgrid", () => review.heatGrid(auth));
  const notes = usePolling("insights", () => review.insights(auth));
  const refused = useRefusal(grid.error ?? notes.error, onRefused);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function check() {
    setBusy(true);
    try {
      const r = await review.runInsights(auth);
      setMessage(r.surges + r.quiet_areas ? `Added ${r.surges} unusual rises and ${r.quiet_areas} quiet areas.` : "Nothing new.");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The check failed.");
    }
    await notes.refresh();
    setBusy(false);
  }
  const dismiss = (id: number) => void review.dismissInsight(auth, id).then(notes.refresh, notes.refresh);
  const placeNotes = notes.data?.filter((i) => i.kind === "surge" || i.kind === "quiet_area") ?? [];

  return (
    <div className="space-y-5">
      {(grid.error !== null || notes.error !== null) && !refused && <Alert>Could not load. Trying again.</Alert>}
      {grid.data && <Grid data={grid.data} />}
      <section className={`${CARD} p-4`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-3xl">
            <h2 className="text-base font-semibold">Unusual rises and quiet areas</h2>
            <p className="text-sm text-muted">
              Checked every hour against the demo history. A rise is more complaints of one kind in one taluka than the history makes likely.
              A quiet area files far fewer than its own past share.
            </p>
          </div>
          <div className="flex items-center gap-3">
            {message && <p role="status" className="text-sm">{message}</p>}
            <Button data-testid="run-insights" busy={busy} disabled={busy} onClick={() => void check()}>Check now</Button>
          </div>
        </div>
        <div className="mt-3"><InsightList items={placeNotes} busy={busy} onDismiss={dismiss} /></div>
      </section>
    </div>
  );
}

/** Open complaints by taluka and kind. A grid, not a map: the data names places and has no coordinates. */
export function Grid({ data }: { data: HeatGrid }) {
  const [picked, setPicked] = useState<string | null>(null);
  const cells = new Map(data.cells.map((c) => [`${c.taluka}|${c.category_id}`, c]));
  const open = picked ? cells.get(picked) : undefined;
  const leftOut = data.left_out.protected + data.left_out.no_place_or_category;
  return (
    <section className={`${CARD} p-4`} data-testid="heat-grid">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="max-w-3xl">
          <h2 className="text-base font-semibold">Open complaints by place and kind</h2>
          <p className="text-sm text-muted">
            Select a cell to see its tickets.
            {leftOut > 0 &&
              ` ${leftOut} open complaints are not in the grid: ${data.left_out.protected} in protected categories, ${data.left_out.no_place_or_category} with no category or place yet.`}
          </p>
        </div>
        {data.max > 0 && (
          <p className="flex items-center gap-1.5 text-xs text-muted" aria-label={`Colour scale from 1 to ${data.max}`}>
            1 {[1, 2, 3, 4, 5].map((s) => <span key={s} className="size-4 rounded-sm" style={{ background: `var(--heat-${s})` }} aria-hidden />)} {data.max}
          </p>
        )}
      </div>
      {data.categories.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No open complaints with a place and a category.</p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="border-separate border-spacing-0.5 text-sm">
            <thead>
              <tr>
                <th className="sticky left-0 bg-surface" />
                {data.categories.map((c) => (
                  <th key={c.category_id} scope="col" className="max-w-28 px-1 pb-1 text-left align-bottom text-xs font-medium leading-tight text-muted">{c.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.talukas.map((taluka) => (
                <tr key={taluka}>
                  <th scope="row" className="sticky left-0 whitespace-nowrap bg-surface pr-3 text-left font-normal text-muted">{taluka}</th>
                  {data.categories.map((c) => {
                    const key = `${taluka}|${c.category_id}`;
                    const cell = cells.get(key);
                    const step = heatStep(cell?.count ?? 0, data.max);
                    return (
                      <td key={c.category_id} className="p-0">
                        {cell ? (
                          <button
                            data-cell={key}
                            aria-pressed={picked === key}
                            title={`${taluka}, ${c.name}: ${cell.count} open`}
                            onClick={() => setPicked(picked === key ? null : key)}
                            className={`h-9 w-full min-w-20 rounded font-semibold tabular-nums ${picked === key ? "ring-2 ring-ink ring-offset-1 ring-offset-surface" : ""}`}
                            style={{ background: `var(--heat-${step})`, color: `var(--heat-ink-${step})` }}
                          >
                            {cell.count}
                          </button>
                        ) : (
                          <span className="block h-9 min-w-20 rounded bg-raised" aria-label={`${taluka}, ${c.name}: none`} />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && (
        <div className="mt-4 animate-rise rounded-lg border border-line p-3 text-sm" data-testid="cell-detail">
          <p className="font-medium">
            {open.taluka}, {data.categories.find((c) => c.category_id === open.category_id)?.name}: {open.count} open
          </p>
          <p className="mt-1 text-muted">
            Tickets{open.count > open.ticket_ids.length ? ` (newest ${open.ticket_ids.length})` : ""}: <span className="font-mono text-ink">{open.ticket_ids.join(", ")}</span>
          </p>
          {open.incidents.length > 0 && (
            <p className="mt-1 text-muted">
              Grouped as <span className="font-mono text-ink">{open.incidents.join(", ")}</span>. <Link className="underline underline-offset-2" to="/officer/incidents">Open incidents</Link>
            </p>
          )}
        </div>
      )}
    </section>
  );
}
