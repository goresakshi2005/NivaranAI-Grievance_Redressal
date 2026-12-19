import { Check, CircleAlert, Layers, Library, LoaderCircle, Minus, ScanText, Send, ShieldCheck, type LucideIcon } from "lucide-react";
import type { StepKey, StepState } from "../shared/api";
import { RuleChip } from "./status";

export type PipelineItem = { key: StepKey; state: StepState; ok?: boolean; title: string; detail?: string | null; rules?: string[]; meta?: string };

const ICON: Record<StepKey, LucideIcon> = { understand: ScanText, policy: ShieldCheck, recall: Library, duplicates: Layers, act: Send };

/** The steps the agents take for one ticket, top to bottom, with where things stand now. */
export default function Pipeline({ items }: { items: PipelineItem[] }) {
  return (
    <ol className="space-y-0" data-testid="pipeline">
      {items.map((item, i) => {
        const Icon = ICON[item.key];
        const done = item.state === "done";
        const running = item.state === "running";
        const idle = !done && !running;
        return (
          <li key={item.key} data-step={item.key} data-state={item.state} className="relative flex gap-3 pb-4 last:pb-0" aria-current={running ? "step" : undefined}>
            {i < items.length - 1 && <span className={`absolute left-[1.05rem] top-9 h-[calc(100%-2.25rem)] w-0.5 ${done ? "bg-brand" : "bg-line"}`} aria-hidden />}
            <span
              className={`relative grid size-9 shrink-0 place-items-center rounded-full transition-colors duration-300 ${
                done ? (item.ok === false ? "bg-warn-soft text-warn-text" : "bg-brand text-on-brand") : running ? "bg-brand-soft text-brand-text ring-2 ring-brand" : "bg-raised text-faint"
              }`}
            >
              {running ? <LoaderCircle className="size-5 animate-spin" aria-hidden /> : <Icon className="size-5" aria-hidden />}
            </span>
            <div className={`min-w-0 flex-1 pt-1.5 text-sm ${idle ? "text-faint" : "text-ink"}`}>
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium">
                {item.title}
                {done && (item.ok === false ? <CircleAlert className="size-4 text-warn-text" aria-hidden /> : <Check className="size-4 text-brand-text" aria-hidden />)}
                {item.state === "skipped" && <Minus className="size-4" aria-hidden />}
                {item.rules?.map((r) => <RuleChip key={r} id={r} />)}
              </p>
              {item.meta && <p className="text-xs text-faint">{item.meta}</p>}
              {item.detail && <p className="mt-0.5 animate-fade-in break-words text-muted">{item.detail}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
