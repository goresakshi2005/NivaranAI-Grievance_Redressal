import type { ReactNode } from "react";
import { CARD } from "./kit";

export const percent = (share: number | null) => (share === null ? "–" : `${Math.round(share * 100)}%`);

/** One headline number. `note` says what it was counted from. */
export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "danger" | "warn" }) {
  const colour = tone === "danger" ? "text-danger-text" : tone === "warn" ? "text-warn-text" : "text-ink";
  return (
    <div className={`${CARD} h-full p-4`}>
      <p className="text-sm text-muted">{label}</p>
      <p className={`mt-1 text-3xl font-semibold tracking-tight ${colour}`}>{value}</p>
      {note && <p className="mt-1 text-xs text-faint">{note}</p>}
    </div>
  );
}

type Table = { columns: string[]; rows: (string | number)[][] };

/** A titled card for a chart, with the same numbers as a table for anyone who cannot or would rather not read the picture. */
export function ChartCard({ title, note, table, children }: { title: string; note?: ReactNode; table?: Table; children: ReactNode }) {
  return (
    <section className={`${CARD} p-4`}>
      <h2 className="text-base font-semibold">{title}</h2>
      {note && <p className="text-sm text-muted">{note}</p>}
      <div className="mt-4">{children}</div>
      {table && table.rows.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-muted hover:text-ink">Show the numbers</summary>
          <div className="mt-2 max-h-64 overflow-auto">
            <table className="w-full text-left tabular-nums">
              <thead>
                <tr className="text-xs text-muted">{table.columns.map((c) => <th key={c} className="py-1 pr-3 font-medium">{c}</th>)}</tr>
              </thead>
              <tbody>
                {table.rows.map((row, i) => (
                  <tr key={i} className="border-t border-line">{row.map((v, j) => <td key={j} className="py-1 pr-3">{v}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}

export type Ranked = { name: string; value: number; hint?: string };

/** Ranked horizontal bars in one colour: the length is the only thing that varies, so the colour says nothing extra. */
export function RankedBars({ rows, unit, empty = "Nothing in this range." }: { rows: Ranked[]; unit: string; empty?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (rows.length === 0) return <p className="text-sm text-muted">{empty}</p>;
  return (
    <ul className="space-y-2 text-sm" data-testid="ranked-bars">
      {rows.map((r) => (
        <li
          key={r.name}
          title={`${r.name}: ${r.value} ${unit}${r.hint ? `. ${r.hint}` : ""}`.trim()}
          className="group grid grid-cols-[minmax(0,11rem)_1fr] items-center gap-3 rounded-md px-1 hover:bg-raised"
        >
          <span className="truncate text-muted group-hover:text-ink">{r.name}</span>
          <span className="flex items-center gap-2">
            <span className="h-3.5 rounded-r bg-[var(--series-1)]" style={{ width: `${(r.value / max) * 82}%`, minWidth: r.value ? 3 : 0 }} aria-hidden />
            <span className="font-medium tabular-nums">{r.value}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Which of the five ramp steps a count falls on. Zero has no step: the cell stays empty. */
export const heatStep = (count: number, max: number) => (count <= 0 || max <= 0 ? 0 : Math.max(1, Math.ceil((count / max) * 5)));
