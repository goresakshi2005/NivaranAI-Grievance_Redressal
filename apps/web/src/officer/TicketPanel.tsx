import { useState, type ReactNode } from "react";
import Drawer, { Tabs } from "../ui/Drawer";
import { Button, Notice, SectionTitle } from "../ui/kit";
import { ActorIcon, ConfidenceMeter, label, PriorityChip, RouteChip, RuleChip, StatusPill, TraceAnchor } from "../ui/status";
import Actions from "./Actions";
import { review, type Contact, type Detail } from "./api";
import Evidence from "./Evidence";
import Pipeline, { type PipelineItem } from "../ui/Pipeline";
import TimeTravel from "./TimeTravel";

const contact = (c: Contact) => [c.display_name, c.phone, c.email].filter(Boolean).join(", ") || "no contact details given";

type Props = { ticket: Detail; auth: string; onClose: () => void; onDone: () => Promise<void> };
type Tab = "summary" | "evidence" | "activity";

const share = (value: number) => `${Math.round(value * 100)}%`;

/** Why the confidence is what it is. The value used is the lower of the model's number and the combined one. */
function Signals({ s }: { s: NonNullable<Detail["confidence_signals"]> }) {
  const parts: [string, string, string][] = [
    ["Model's own estimate", share(s.model), "What the AI said about itself"],
    ["Lead over runner-up", share(s.margin), "How far ahead of the next best category"],
    ["Similar past cases agree", s.neighbours === null ? "no history" : share(s.neighbours), "Share of the nearest past cases filed under this category"],
    ["Complaint complete", share(s.complete), "Fewer missing details, more certainty"],
  ];
  return (
    <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="confidence-signals">
      {parts.map(([name, value, title]) => (
        <div key={name} title={title} className="rounded-lg bg-raised px-3 py-2">
          <dt className="text-xs text-muted">{name}</dt>
          <dd className="font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const STEP_NAME = { understand: "Understand the complaint", policy: "Check policy", recall: "Recall similar cases", duplicates: "Look for duplicates", act: "Act" } as const;

/** The same steps the citizen saw, with the reasons only an officer may read. */
const pipeline = (ticket: Detail): PipelineItem[] =>
  ticket.progress.steps.map((s) => ({
    key: s.key, state: s.state, ok: s.ok, rules: s.rules, title: STEP_NAME[s.key], detail: s.reason,
    meta: s.ts ? `${new Date(s.ts).toLocaleTimeString("en-IN")}${s.confidence != null ? ` · confidence ${Math.round(s.confidence * 100)}%` : ""}` : undefined,
  }));

const Block = ({ children }: { children: ReactNode }) => <div className="rounded-xl border border-line p-4">{children}</div>;

/** One ticket, opened over the queue: what it says, why it was routed this way, and what the officer can do. */
export default function TicketPanel({ ticket, auth, onClose, onDone }: Props) {
  const [tab, setTab] = useState<Tab>("summary");
  const [showOriginal, setShowOriginal] = useState(false);
  const [revealed, setRevealed] = useState<Contact | null>(null);
  const [failed, setFailed] = useState(false);
  const [moment, setMoment] = useState<number | null>(null); // null follows the newest row
  const at = Math.min(moment ?? Infinity, ticket.audit.length - 1);
  const c = ticket.citizen;
  const k = ticket.classification;
  const terms = ticket.priority_terms;

  async function reveal() {
    try {
      setRevealed(await review.revealContact(auth, ticket.ticket_id));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  const header = (
    <>
      <h2 className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xl font-semibold">{ticket.ticket_id}</span>
        <StatusPill status={ticket.status} />
        <PriorityChip priority={ticket.priority_label} score={ticket.priority_score} />
        <RouteChip route={ticket.route} />
      </h2>
      <p className="mt-1 text-sm text-muted">
        {ticket.category ? ticket.category.subcategory : "Not classified"} · {[ticket.locality, ticket.taluka].filter(Boolean).join(", ") || "place unknown"}
      </p>
    </>
  );

  return (
    <Drawer title={ticket.ticket_id} header={header} onClose={onClose} footer={<Actions ticket={ticket} auth={auth} onDone={onDone} />}>
      <Tabs tabs={[["summary", "Summary"], ["evidence", "Evidence"], ["activity", `Activity (${ticket.audit.length})`]]} value={tab} onChange={setTab} />
      {tab === "summary" && (
        <div className="mt-4 space-y-4 text-sm">
          <Block>
            <SectionTitle note={ticket.needs_summary ? undefined : "(AI-generated, may contain mistakes)"}>Summary</SectionTitle>
            <p className="mt-1 break-words">{ticket.summary}</p>
            {ticket.original_text === null ? (
              <p className="mt-2 text-muted">The original text is hidden because this category protects the citizen's identity.</p>
            ) : (
              <div className="mt-2">
                <Button variant="link" onClick={() => setShowOriginal((v) => !v)}>{showOriginal ? "Hide" : "Show"} original text</Button>
                {showOriginal && <p className="mt-1 whitespace-pre-wrap break-words rounded-lg bg-raised p-3">{ticket.original_text}</p>}
              </div>
            )}
            <p className="mt-3">Citizen: {typeof c !== "string" ? contact(c) : revealed ? contact(revealed) : c}</p>
            {ticket.can_reveal_contact && !revealed && (
              <Button data-testid="reveal" variant="link" className="mt-1" onClick={() => void reveal()}>Reveal contact (this is logged)</Button>
            )}
            {failed && <Notice className="mt-2">The contact details could not be opened.</Notice>}
            <p className="mt-2 text-muted">{ticket.needs_summary ? "Mood: not assessed." : `Mood: ${ticket.sentiment}.`} Urgency: {ticket.urgency}.</p>
          </Block>

          {ticket.repeat_of && (
            <Notice tone="warn" role="note">Reported again: the same problem in the same place was closed as <strong className="font-mono">{ticket.repeat_of}</strong>. The earlier fix may not have held.</Notice>
          )}
          {ticket.out_of_scope_suspected && !ticket.category && (
            <Notice tone="warn" role="note">
              The AI found no category that fits, so this may be outside what this office handles. You decide.
              {k && k.nearest_departments.length > 0 && <> Closest departments by description (a weak hint): {k.nearest_departments.map((d) => d.department).join(", ")}.</>}
            </Notice>
          )}
          {(ticket.disputes.length > 0 || ticket.escalations.some((e) => e.kind !== "dispute")) && (
            <div className="space-y-2">
              {ticket.disputes.map((d) => (
                <Notice key={d.ts} tone="warn" role="note" className="break-words">The citizen disputed the fix ({new Date(d.ts).toLocaleString("en-IN")}): {d.reason}</Notice>
              ))}
              {ticket.escalations.filter((e) => e.kind !== "dispute").map((e) => (
                <Notice key={e.id} role="note" className="break-words">{e.kind === "recurrence" ? "Hotspot" : `Escalation level ${e.level}`}: {e.reason}</Notice>
              ))}
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            <Block>
              <SectionTitle>Routing</SectionTitle>
              <p className="mt-1">{ticket.assignee ? `Assigned to: ${ticket.assignee}` : `Proposed department: ${ticket.department?.name ?? "none"}`}</p>
              {ticket.webhooks.map((w) => (
                <p key={w.id} className="mt-1 text-muted">
                  Mock {label(w.kind)} {w.mock_webhook_id}: {w.response_code !== null && w.response_code < 300 ? "delivered" : `failed (${w.response_code ?? "no answer"})`}
                </p>
              ))}
              {ticket.resolution_text && (
                <p className="mt-2 break-words">{["RESOLVED_PENDING_CONFIRMATION", "CLOSED"].includes(ticket.status) ? "Resolution" : "Disputed resolution"}: {ticket.resolution_text}</p>
              )}
              {ticket.trace_url && <p className="mt-2">Public decision trace: <TraceAnchor url={ticket.trace_url} label={`Trace of ${ticket.ticket_id}`} /></p>}
            </Block>
            <Block>
              <SectionTitle>Priority: {ticket.priority_label} <span className="font-normal text-faint">score {ticket.priority_score}</span></SectionTitle>
              <dl className="mt-2 grid grid-cols-2 gap-2">
                {([["Severity", terms.severity], ["Urgency", terms.urgency], ["Area affected", terms.scope], ["People reporting", terms.people_reporting]] as const).map(([name, value]) => (
                  <div key={name} className="rounded-lg bg-raised px-3 py-2">
                    <dt className="text-xs text-muted">{name}</dt>
                    <dd className="font-semibold tabular-nums">+{value}</dd>
                  </div>
                ))}
              </dl>
            </Block>
          </div>

          <Block>
            <SectionTitle>Category: {ticket.category ? `${ticket.category.subcategory} (${ticket.category.id})` : "not classified"}</SectionTitle>
            {ticket.confidence !== null && k?.by === "AI_SYSTEM" && (
              <p className="mt-1 flex items-center gap-2 text-muted">AI confidence <ConfidenceMeter value={ticket.confidence} /> an estimate</p>
            )}
            {ticket.confidence_signals && k?.by === "AI_SYSTEM" && <Signals s={ticket.confidence_signals} />}
            {k && <p className="mt-2 break-words">{k.rationale}</p>}
            {k && k.alternatives.length > 0 && (
              <p className="mt-1 text-muted">Also considered: {k.alternatives.map((a) => `${a.subcategory ?? a.category_id} (${Math.round(a.confidence * 100)}%)`).join(", ")}</p>
            )}
          </Block>

          <Block>
            <SectionTitle>Policy rules applied</SectionTitle>
            <ul className="mt-2 space-y-2">
              {ticket.rules.map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline gap-2"><RuleChip id={r.id} /> <span>{r.meaning}</span></li>
              ))}
            </ul>
          </Block>
        </div>
      )}
      {tab === "evidence" && <Evidence ticket={ticket} auth={auth} onDone={onDone} />}
      {tab === "activity" && (
        <div className="mt-4 space-y-4">
        <Block>
          <SectionTitle note={ticket.progress.entry === "dispute" ? "(the run after the dispute)" : undefined}>What the agents did</SectionTitle>
          <div className="mt-3"><Pipeline items={pipeline(ticket)} /></div>
        </Block>
        <TimeTravel ticket={ticket} at={at} onChange={(i) => setMoment(i === ticket.audit.length - 1 ? null : i)} />
        <ol className="space-y-4 border-l-2 border-line pl-4 text-sm">
          {ticket.audit.map((a, i) => (
            <li key={a.audit_id} className={`relative transition-opacity ${i > at ? "opacity-35" : ""}`}>
              <span className="absolute -left-[1.4rem] top-1 size-2.5 rounded-full bg-brand ring-4 ring-surface" aria-hidden />
              <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-faint">
                <ActorIcon actor={a.actor_type} /> {new Date(a.ts).toLocaleString("en-IN")} · {label(a.actor_type)} · {label(a.action)}
                {a.confidence !== null && ` · ${Math.round(a.confidence * 100)}%`}
              </p>
              <p className="break-words">{a.reason}</p>
            </li>
          ))}
        </ol>
        </div>
      )}
    </Drawer>
  );
}
