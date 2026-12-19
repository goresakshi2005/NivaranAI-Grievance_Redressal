import { Moon, RotateCcw, TrendingUp, type LucideIcon } from "lucide-react";
import { Badge, Button, type Tone } from "../ui/kit";
import type { Insight } from "./api";

const KIND: Partial<Record<Insight["kind"], [string, Tone, LucideIcon]>> = {
  surge: ["Unusual rise", "orange", TrendingUp],
  quiet_area: ["Quiet area", "info", Moon],
  repeat_failure: ["Reported again", "warn", RotateCcw],
};

/** Notes the system made by counting. Each is a prompt to look, and an officer can put it away. */
export default function InsightList({ items, busy, onDismiss }: { items: Insight[]; busy?: boolean; onDismiss: (id: number) => void }) {
  if (items.length === 0) return <p className="text-sm text-muted">Nothing to point out right now.</p>;
  return (
    <ul className="space-y-3" data-testid="insights">
      {items.map((i) => {
        const [name, tone, Icon] = KIND[i.kind] ?? [i.kind.replaceAll("_", " "), "neutral" as Tone, TrendingUp];
        return (
          <li key={i.id} data-kind={i.kind} className="flex items-start gap-3 rounded-lg border border-line p-3 text-sm">
            <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 font-medium"><Badge tone={tone}>{name}</Badge>{i.title}</p>
              <p className="mt-1 break-words text-muted">{i.body}</p>
              <p className="mt-1 text-xs text-faint">
                {new Date(i.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · counted by the {i.made_by === "AI_SYSTEM" ? "pipeline" : "scheduler"}
              </p>
            </div>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDismiss(i.id)}>Dismiss</Button>
          </li>
        );
      })}
    </ul>
  );
}
