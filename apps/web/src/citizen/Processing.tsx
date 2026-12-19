import { useEffect, useRef, useState } from "react";
import { api, type Progress, type ProgressStep } from "../shared/api";
import type { Strings } from "../shared/i18n";
import Pipeline, { type PipelineItem } from "../ui/Pipeline";

const TITLE = { understand: "stepUnderstand", policy: "stepPolicy", recall: "stepRecall", duplicates: "stepDuplicates", act: "stepAct" } as const;
const POLL_MS = 800;
const REVEAL_MS = 500; // a finished step is shown at least this long after the one before it
const GIVE_UP_MS = 90_000; // then the tracker takes over; the ticket is with an officer in any case

function detail(step: ProgressStep, t: Strings): string | null {
  const f = step.facts;
  if (!f) return null; // a protected ticket: the step name and state only
  if (step.ok === false) return t.stepHandedOver;
  switch (step.key) {
    case "understand":
      return f.category ? t.factCategory.replace("{value}", f.category) : null;
    case "policy":
      return f.route === "auto" ? t.factAuto : t.factHuman;
    case "recall":
      return t.factCases.replace("{count}", String(f.cases ?? 0));
    case "duplicates":
      return f.linked ? t.factLinked : t.factNotLinked;
    case "act":
      return f.department ? t.factSent.replace("{value}", f.department) : t.factOfficer;
  }
}

/** What the citizen sees for each step. `shown` is how many finished steps have been revealed so far. */
export function itemsFor(progress: Progress, t: Strings, shown = progress.steps.length): PipelineItem[] {
  return progress.steps.map((step, i) => {
    // One step at a time: everything after the one being revealed waits, whatever the server already knows.
    const state = i < shown ? step.state : i > shown ? "waiting" : step.state === "done" ? "running" : step.state;
    return { key: step.key, state, ok: step.ok, title: t[TITLE[step.key]], detail: state === "done" ? detail(step, t) : null };
  });
}

/** Polls the pipeline of a ticket just filed and shows its steps finishing one after another. */
export default function Processing({ citizenId, ticketId, t }: { citizenId: string; ticketId: string; t: Strings }) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [shown, setShown] = useState(0);
  const started = useRef(Date.now());

  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const next = await api.progress(citizenId, ticketId);
        if (stop) return;
        setProgress(next);
        if (next.finished) return;
      } catch {
        /* try again below */
      }
      if (!stop && Date.now() - started.current < GIVE_UP_MS) timer = setTimeout(load, POLL_MS);
    }
    void load();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [citizenId, ticketId]);

  const finishedSteps = progress ? progress.steps.filter((s) => s.state !== "running" && s.state !== "waiting").length : 0;
  useEffect(() => {
    if (shown >= finishedSteps) return;
    const timer = setTimeout(() => setShown((n) => n + 1), REVEAL_MS);
    return () => clearTimeout(timer);
  }, [shown, finishedSteps]);

  if (!progress) return null;
  const allShown = progress.finished && shown >= progress.steps.length;
  return (
    <section className="rounded-xl border border-line p-4 text-left" aria-live="polite" data-testid="processing" data-finished={allShown}>
      <h3 className="mb-3 text-sm font-semibold text-muted">{allShown ? t.processingDone : t.processingTitle}</h3>
      <Pipeline items={itemsFor(progress, t, shown)} />
    </section>
  );
}
