import { Activity, ChartColumn, Grid3x3, Layers, LayoutDashboard, ListChecks, ScrollText, ShieldAlert, SlidersHorizontal, Timer, type LucideIcon } from "lucide-react";
import { lazy, Suspense, useEffect, useState, type ReactElement } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api, type Health } from "../shared/api";
import HealthBanner from "../shared/HealthBanner";
import { Logo, Skeleton, ThemeSwitch } from "../ui/kit";
import AuditLog from "./AuditLog";
import Categories from "./Categories";
import Hotspots from "./Hotspots";
import Incidents from "./Incidents";
import Overview from "./Overview";
import Queue from "./Queue";
import RedTeam from "./RedTeam";
import SlaBoard from "./SlaBoard";
import Traces from "./Traces";

// The chart library is large and only this page draws with it, so it is fetched when the page is opened.
const Analytics = lazy(() => import("./Analytics"));

type Page = { path: string; name: string; blurb: string; icon: LucideIcon; element: ReactElement };

// One list drives the sidebar, the routes and the page headings.
const GROUPS: [string, Page[]][] = [
  ["Work", [
    { path: "", name: "Overview", blurb: "Where things stand right now, and what is worth a look first.", icon: LayoutDashboard, element: <Overview /> },
    { path: "queue", name: "Review queue", blurb: "Open complaints, highest priority first. Select a ticket to act on it.", icon: ListChecks, element: <Queue /> },
    { path: "incidents", name: "Incidents", blurb: "Complaints about one problem, grouped. Each keeps its own number and status.", icon: Layers, element: <Incidents /> },
    { path: "sla", name: "SLA board", blurb: "Which tickets are about to run late, where problems repeat and where work piles up.", icon: Timer, element: <SlaBoard /> },
  ]],
  ["Insight", [
    { path: "analytics", name: "Analytics", blurb: "How many complaints came in, where they went and how long they took. Counts only.", icon: ChartColumn, element: <Analytics /> },
    { path: "hotspots", name: "Hotspots", blurb: "Where open complaints are piling up, unusual rises, and places that have gone quiet.", icon: Grid3x3, element: <Hotspots /> },
  ]],
  ["Trust", [
    { path: "traces", name: "Traces", blurb: "The public decision trace of every complaint.", icon: Activity, element: <Traces /> },
    { path: "audit", name: "Audit log", blurb: "Everything the AI, officers, citizens and the scheduler did, newest first.", icon: ScrollText, element: <AuditLog /> },
    { path: "red-team", name: "Red team", blurb: "Try to trick the system and see what the policy rules allow.", icon: ShieldAlert, element: <RedTeam /> },
  ]],
  ["Setup", [
    { path: "categories", name: "Category policy", blurb: "The category master with its policy flags, read live from the database.", icon: SlidersHorizontal, element: <Categories /> },
  ]],
];
const PAGES = GROUPS.flatMap(([, pages]) => pages);

const link = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${
    isActive ? "bg-brand-soft font-semibold text-brand-text" : "text-muted hover:bg-raised hover:text-ink"
  }`;

export default function OfficerApp() {
  const { pathname } = useLocation();
  const here = pathname.replace(/^\/officer\/?/, "").replace(/\/$/, "");
  const page = PAGES.find((p) => p.path === here) ?? PAGES[0];
  return (
    <div className="min-h-screen bg-canvas text-ink lg:flex">
      <aside className="border-line bg-surface max-lg:border-b lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-60 lg:shrink-0 lg:flex-col lg:border-r">
        <div className="flex items-center justify-between px-4 py-4">
          <Logo tagline="Officer console" />
          <span className="lg:hidden"><ThemeSwitch label="Switch between light and dark" /></span>
        </div>
        <nav aria-label="Officer console" className="flex gap-1 overflow-x-auto px-2 pb-2 lg:flex-1 lg:flex-col lg:gap-0 lg:overflow-visible lg:px-3">
          {GROUPS.map(([group, pages]) => (
            <div key={group} className="flex gap-1 lg:mb-4 lg:flex-col">
              <p className="hidden px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-faint lg:block">{group}</p>
              {pages.map((p) => (
                <NavLink key={p.path} to={`/officer/${p.path}`} end={p.path === ""} className={link}>
                  <p.icon className="size-4 shrink-0" aria-hidden />
                  {p.name}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="hidden items-center justify-between border-t border-line px-4 py-3 text-sm lg:flex">
          <span className="flex gap-3"><Link className="text-muted underline underline-offset-2 hover:text-ink" to="/citizen">Citizen app</Link><Link className="text-muted underline underline-offset-2 hover:text-ink" to="/public">Open figures</Link></span>
          <ThemeSwitch label="Switch between light and dark" />
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <HealthBanner />
        <header className="flex flex-wrap items-end justify-between gap-3 border-b border-line bg-surface px-4 py-4 md:px-8">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{page.name}</h1>
            <p className="mt-0.5 max-w-3xl text-sm text-muted">{page.blurb}</p>
          </div>
          <Services />
        </header>
        <main className="px-4 py-5 md:px-8 md:py-6">
          <Suspense fallback={<Skeleton rows={6} />}>
          <Routes>
            {PAGES.map((p) => (p.path === "" ? <Route key="index" index element={p.element} /> : <Route key={p.path} path={p.path} element={p.element} />))}
          </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
}

const SERVICES: [keyof Health, string][] = [["db", "Database"], ["llm", "AI"], ["stt", "Voice"], ["langfuse", "Tracing"]];

/** What the system can do right now. Grey means switched off, which is a valid way to run it. */
function Services() {
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    api.health().then(setHealth, () => {});
  }, []);
  if (!health) return null;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Services">
      {SERVICES.map(([key, name]) => {
        const state = health[key];
        const colour = state === "ok" ? "bg-ok-text" : state === "disabled" ? "bg-line-strong" : "bg-danger";
        return (
          <li key={key} className="inline-flex items-center gap-1.5" title={`${name}: ${state}`}>
            <span className={`size-2 rounded-full ${colour}`} aria-hidden />
            {name}
            <span className="sr-only">: {state}</span>
          </li>
        );
      })}
    </ul>
  );
}
