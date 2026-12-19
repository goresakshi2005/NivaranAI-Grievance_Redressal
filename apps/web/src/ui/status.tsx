// How ticket facts look everywhere: one colour per status, priority, lane and actor.
import { Bot, Clock, ExternalLink, Hand, UserRound } from "lucide-react";
import { Badge, type Tone } from "./kit";

/** "UNDER_REVIEW" -> "under review". */
export const label = (code: string) => code.toLowerCase().replaceAll("_", " ");

const STATUS_TONE: Record<string, Tone> = {
  SUBMITTED: "info",
  UNDER_REVIEW: "violet",
  ASSIGNED: "brand",
  IN_PROGRESS: "brand",
  RESOLVED_PENDING_CONFIRMATION: "warn",
  REOPENED: "orange",
  CLOSED: "neutral",
  REJECTED: "danger",
};

/** `text` is the translated name on the citizen side; officers see the status code in plain words. */
export function StatusPill({ status, text }: { status: string; text?: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{text ?? label(status)}</Badge>;
}

const PRIORITY_TONE: Record<string, Tone> = { CRITICAL: "alarm", HIGH: "orange", MEDIUM: "warn", LOW: "neutral" };

export function PriorityChip({ priority, score }: { priority: string; score?: number }) {
  return <Badge tone={PRIORITY_TONE[priority] ?? "neutral"} title={score === undefined ? undefined : `Score ${score}`}>{priority}</Badge>;
}

export function RouteChip({ route }: { route: "auto" | "human" | null }) {
  if (!route) return null;
  return <Badge tone={route === "auto" ? "info" : "violet"}>{route.toUpperCase()}</Badge>;
}

export function RuleChip({ id, title }: { id: string; title?: string }) {
  return <Badge mono title={title}>{id}</Badge>;
}

type Risk = "LOW" | "MEDIUM" | "HIGH";
const RISK_TONE: Record<Risk, Tone> = { HIGH: "orange", MEDIUM: "warn", LOW: "neutral" };

export function RiskChip({ label: risk, level }: { label: Risk | null; level: number }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {risk ? <Badge tone={RISK_TONE[risk]} title="Estimated from demo history">{risk}</Badge> : <span className="text-faint">Not checked yet</span>}
      {level > 0 && <Badge tone="alarm">Escalated, level {level}</Badge>}
    </span>
  );
}

export function TraceAnchor({ url, label: name }: { url: string; label: string }) {
  return (
    <a className="inline-flex items-center gap-1 font-medium text-brand-text underline underline-offset-2 hover:no-underline" href={url} target="_blank" rel="noreferrer" aria-label={name}>
      Open <ExternalLink className="size-3.5" aria-hidden />
    </a>
  );
}

/** The AI's stated confidence as a bar. It is an estimate, which the title says. */
export function ConfidenceMeter({ value }: { value: number | null }) {
  if (value === null) return <span className="text-faint">None</span>;
  const percent = Math.round(value * 100);
  const colour = percent >= 80 ? "bg-brand" : percent >= 60 ? "bg-warn-text" : "bg-danger";
  return (
    <span className="inline-flex items-center gap-2" title="The AI's own estimate">
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-raised" aria-hidden>
        <span className={`block h-full rounded-full ${colour}`} style={{ width: `${percent}%` }} />
      </span>
      <span className="tabular-nums">{percent}%</span>
    </span>
  );
}

export type Actor = "AI_SYSTEM" | "HUMAN_OFFICER" | "CITIZEN" | "SCHEDULER";
const ACTOR = { AI_SYSTEM: Bot, HUMAN_OFFICER: UserRound, CITIZEN: Hand, SCHEDULER: Clock };
export const ACTORS = Object.keys(ACTOR) as Actor[];

export function ActorIcon({ actor }: { actor: Actor }) {
  const Icon = ACTOR[actor] ?? UserRound;
  return <Icon className="inline size-4 shrink-0 text-faint" aria-hidden />;
}
