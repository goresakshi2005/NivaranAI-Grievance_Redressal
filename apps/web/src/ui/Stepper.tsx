import { Check } from "lucide-react";

/** Steps of a journey. Those before `current` are done; `current` is where things stand now. */
export default function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="flex items-start">
      {steps.map((name, i) => {
        const done = i < current;
        const now = i === current;
        return (
          <li key={i} className="relative flex flex-1 flex-col items-center text-center" aria-current={now ? "step" : undefined}>
            {i > 0 && <span className={`absolute right-1/2 top-3.5 h-0.5 w-full -translate-y-1/2 ${i <= current ? "bg-brand" : "bg-line"}`} aria-hidden />}
            <span
              className={`relative z-[1] grid size-7 place-items-center rounded-full text-xs font-semibold ${
                done ? "bg-brand text-on-brand" : now ? "bg-surface text-brand-text ring-2 ring-brand" : "bg-raised text-faint"
              }`}
            >
              {done ? <Check className="size-4" aria-hidden /> : i + 1}
            </span>
            <span className={`mt-1.5 px-0.5 text-[11px] leading-tight ${now ? "font-semibold text-ink" : "text-muted"}`}>{name}</span>
          </li>
        );
      })}
    </ol>
  );
}
