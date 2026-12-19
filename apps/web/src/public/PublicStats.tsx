import { ChevronLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { storage } from "../citizen/storage";
import { LANGUAGES, strings, type Language, type Strings } from "../shared/i18n";
import { percent, RankedBars, Stat } from "../ui/charts";
import { CARD, Logo, Notice, Skeleton, ThemeSwitch } from "../ui/kit";

export type PublicFigures = {
  small_cell_min: number;
  totals: { received: number | null; open: number | null; closed: number | null };
  median_resolve_days: number | null;
  on_time_share: number | null;
  decided_by_ai_share: number | null;
  reopen_rate: number | null;
  by_department: { department: string; received: number; on_time_share: number | null }[];
  by_taluka: { taluka: string; received: number }[];
  withheld: { departments: number; talukas: number };
};
export type PublicCost = {
  model: string;
  complaints: number | null;
  avg_input_tokens: number | null;
  avg_output_tokens: number | null;
  avg_calls: number | null;
  avg_cost_usd: number | null;
  avg_cost_inr: number | null;
};

const get = <T,>(path: string) => fetch(path).then((r) => (r.ok ? (r.json() as Promise<T>) : Promise.reject(new Error(r.statusText))));

/** What the cost line says: rupees when the exchange rate is set, dollars when only the price is, tokens alone otherwise. */
export function costText(c: PublicCost, t: Strings): string | null {
  if (c.avg_input_tokens === null || c.avg_output_tokens === null) return null;
  const tokens = t.pubTokens
    .replace("{input}", c.avg_input_tokens.toLocaleString("en-IN"))
    .replace("{output}", c.avg_output_tokens.toLocaleString("en-IN"))
    .replace("{calls}", String(c.avg_calls));
  const amount = c.avg_cost_inr !== null ? `₹${c.avg_cost_inr.toFixed(2)}` : c.avg_cost_usd !== null ? `$${c.avg_cost_usd.toFixed(4)}` : null;
  return `${tokens} ${amount ? t.pubCost.replace("{amount}", amount) : t.pubCostUnset}`;
}

/** Figures anyone may see, with no login. Counts only; the server withholds small groups and sensitive complaints by place. */
export default function PublicStats() {
  const [language, setLanguage] = useState<Language>(storage.language() ?? "en");
  const [data, setData] = useState<PublicFigures | null>(null);
  const [cost, setCost] = useState<PublicCost | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    get<PublicFigures>("/api/public/stats").then(setData, () => setFailed(true));
    get<PublicCost>("/api/public/cost").then(setCost, () => {});
  }, []);
  const t = strings[language];
  return (
    <div className="min-h-screen bg-canvas text-ink" lang={language}>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-3 px-4 py-3">
          <Logo tagline={t.publicTitle} />
          <div className="flex shrink-0 items-center gap-1">
            <select
              aria-label={t.changeLanguage}
              className="rounded-lg border border-line-strong bg-surface px-2 py-1.5 text-sm"
              value={language}
              onChange={(e) => setLanguage(e.target.value as Language)}
            >
              {LANGUAGES.map((l) => <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>)}
            </select>
            <ThemeSwitch label={t.theme} />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-5 px-4 py-6">
        <div>
          <Link to="/citizen" className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink"><ChevronLeft className="size-4" aria-hidden />{t.pubBack}</Link>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">{t.publicTitle}</h1>
          <p className="mt-1 text-muted">{t.publicIntro}</p>
        </div>
        {failed && <Notice>{t.pubLoadError}</Notice>}
        {!data && !failed && <Skeleton rows={5} />}
        {data && <Figures data={data} cost={cost} t={t} />}
      </main>
    </div>
  );
}

export function Figures({ data, cost, t }: { data: PublicFigures; cost: PublicCost | null; t: Strings }) {
  const withheld = t.pubWithheld.replace("{n}", String(data.small_cell_min));
  const number = (n: number | null) => (n === null ? "–" : n.toLocaleString("en-IN"));
  const note = (value: unknown) => (value === null ? withheld : undefined);
  const costLine = cost && costText(cost, t);
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3" data-testid="public-tiles">
        <Stat label={t.pubReceived} value={number(data.totals.received)} note={note(data.totals.received)} />
        <Stat label={t.pubOpen} value={number(data.totals.open)} note={note(data.totals.open)} />
        <Stat label={t.pubClosed} value={number(data.totals.closed)} note={note(data.totals.closed)} />
        <Stat label={t.pubMedian} value={data.median_resolve_days === null ? "–" : data.median_resolve_days.toFixed(1)} note={note(data.median_resolve_days)} />
        <Stat label={t.pubOnTime} value={percent(data.on_time_share)} note={note(data.on_time_share)} />
        <Stat label={t.pubAi} value={percent(data.decided_by_ai_share)} note={note(data.decided_by_ai_share)} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className={`${CARD} p-4`}>
          <h2 className="text-base font-semibold">{t.pubByDept}</h2>
          {data.by_department.length === 0 ? (
            <p className="mt-3 text-sm text-muted">{t.pubNoData}</p>
          ) : (
            <table className="mt-3 w-full text-left text-sm tabular-nums">
              <thead>
                <tr className="text-xs text-muted">
                  <th className="py-1 pr-3 font-medium">{t.pubDeptCol}</th>
                  <th className="py-1 pr-3 font-medium">{t.pubReceivedCol}</th>
                  <th className="py-1 font-medium">{t.pubOnTimeCol}</th>
                </tr>
              </thead>
              <tbody>
                {data.by_department.map((d) => (
                  <tr key={d.department} className="border-t border-line">
                    <td className="py-1.5 pr-3">{d.department}</td>
                    <td className="py-1.5 pr-3">{d.received}</td>
                    <td className="py-1.5">{percent(d.on_time_share)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section className={`${CARD} p-4`}>
          <h2 className="text-base font-semibold">{t.pubByTaluka}</h2>
          <p className="mb-3 text-sm text-muted">{t.pubTalukaNote}</p>
          <RankedBars rows={data.by_taluka.map((r) => ({ name: r.taluka, value: r.received }))} unit="" empty={t.pubNoData} />
        </section>
      </div>
      {cost && costLine && (
        <section className={`${CARD} p-4`} data-testid="cost-meter">
          <h2 className="text-base font-semibold">{t.pubCostTitle}</h2>
          <p className="mt-1 text-sm text-muted">{costLine}</p>
          <p className="mt-1 text-xs text-faint">{cost.model}</p>
        </section>
      )}
      <p className="text-sm text-muted">{t.pubPrivacy.replace("{n}", String(data.small_cell_min))}</p>
    </>
  );
}
