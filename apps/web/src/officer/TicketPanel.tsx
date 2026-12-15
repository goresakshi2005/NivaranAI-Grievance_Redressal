import { useState } from "react";
import Actions from "./Actions";
import { review, type Contact, type Detail } from "./api";
import Evidence from "./Evidence";
import { ACTOR_ICON } from "./AuditLog";
import { Chip, label, TraceAnchor } from "./QueueTable";

const contact = (c: Contact) => [c.display_name, c.phone, c.email].filter(Boolean).join(", ") || "no contact details given";

type Props = { ticket: Detail; auth: string; onClose: () => void; onDone: () => Promise<void> };

/** One ticket with its officer actions. M9 adds the full review packet. */
export default function TicketPanel({ ticket, auth, onClose, onDone }: Props) {
  const [showOriginal, setShowOriginal] = useState(false);
  const [revealed, setRevealed] = useState<Contact | null>(null);
  const [failed, setFailed] = useState(false);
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
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 text-sm" aria-label={ticket.ticket_id}>
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">{ticket.ticket_id} <span className="text-sm font-normal text-slate-600">{label(ticket.status)}</span></h2>
        <button className="text-teal-800 underline" onClick={onClose}>Close</button>
      </div>
      <div className="mt-3 grid gap-6 md:grid-cols-2">
        <div className="space-y-3">
          <div>
            <h3 className="font-medium">Summary {!ticket.needs_summary && <span className="font-normal text-slate-500">(AI-generated, may contain mistakes)</span>}</h3>
            <p className="mt-1 break-words">{ticket.summary}</p>
          </div>
          {ticket.original_text === null ? (
            <p className="text-slate-600">The original text is hidden because this category protects the citizen's identity.</p>
          ) : (
            <div>
              <button className="text-teal-800 underline" onClick={() => setShowOriginal((v) => !v)}>{showOriginal ? "Hide" : "Show"} original text</button>
              {showOriginal && <p className="mt-1 whitespace-pre-wrap break-words rounded bg-slate-50 p-2">{ticket.original_text}</p>}
            </div>
          )}
          <div>
            <p>Citizen: {typeof c !== "string" ? contact(c) : revealed ? contact(revealed) : c}</p>
            {ticket.can_reveal_contact && !revealed && (
              <button data-testid="reveal" className="mt-1 text-teal-800 underline" onClick={() => void reveal()}>Reveal contact (this is logged)</button>
            )}
            {failed && <p role="alert" className="text-red-800">The contact details could not be opened.</p>}
          </div>
          <p>{ticket.needs_summary ? "Mood: not assessed." : `Mood: ${ticket.sentiment}.`} Urgency: {ticket.urgency}.</p>
          <p>{ticket.assignee ? `Assigned to: ${ticket.assignee}` : `Proposed department: ${ticket.department?.name ?? "none"}`}</p>
          {ticket.webhooks.map((w) => (
            <p key={w.id}>
              Mock {label(w.kind)} {w.mock_webhook_id}: {w.response_code !== null && w.response_code < 300 ? "delivered" : `failed (${w.response_code ?? "no answer"})`}
            </p>
          ))}
          {ticket.disputes.map((d) => (
            <p key={d.ts} className="break-words rounded bg-amber-50 p-2">The citizen disputed the fix ({new Date(d.ts).toLocaleString("en-IN")}): {d.reason}</p>
          ))}
          {ticket.escalations.filter((e) => e.kind !== "dispute").map((e) => (
            <p key={e.id} className="break-words text-red-900">{e.kind === "recurrence" ? "Hotspot" : `Escalation level ${e.level}`}: {e.reason}</p>
          ))}
          {ticket.trace_url && <p>Public decision trace: <TraceAnchor url={ticket.trace_url} label={`Trace of ${ticket.ticket_id}`} /></p>}
          {ticket.resolution_text && <p className="break-words">{["RESOLVED_PENDING_CONFIRMATION", "CLOSED"].includes(ticket.status) ? "Resolution" : "Disputed resolution"}: {ticket.resolution_text}</p>}
          <div>
            <h3 className="font-medium">
              Category: {ticket.category ? `${ticket.category.subcategory} (${ticket.category.id})` : "not classified"}
              {ticket.confidence !== null && k?.by === "AI_SYSTEM" && <span className="font-normal text-slate-500"> AI confidence {Math.round(ticket.confidence * 100)}%, an estimate</span>}
            </h3>
            {k && <p className="mt-1 break-words">{k.rationale}</p>}
            {k && k.alternatives.length > 0 && (
              <p className="text-slate-600">Also considered: {k.alternatives.map((a) => `${a.subcategory ?? a.category_id} (${Math.round(a.confidence * 100)}%)`).join(", ")}</p>
            )}
          </div>
          <div>
            <h3 className="font-medium">Priority: {ticket.priority_label} <span className="font-normal text-slate-500">score {ticket.priority_score}</span></h3>
            <p className="text-slate-600">Severity {terms.severity} + urgency {terms.urgency} + area affected {terms.scope} + people reporting {terms.people_reporting}</p>
          </div>
          <div>
            <h3 className="font-medium">Policy rules applied</h3>
            <ul className="mt-1 space-y-2">
              {ticket.rules.map((r) => (
                <li key={r.id}><Chip>{r.id}</Chip> {r.meaning}</li>
              ))}
            </ul>
          </div>
        </div>
        <div>
          <h3 className="font-medium">What happened</h3>
          <ol className="mt-1 space-y-2 border-l-2 border-slate-200 pl-3">
            {ticket.audit.map((a) => (
              <li key={a.audit_id}>
                <p className="text-xs text-slate-500">
                  {ACTOR_ICON[a.actor_type]} {new Date(a.ts).toLocaleString("en-IN")} · {label(a.actor_type)} · {label(a.action)}
                  {a.confidence !== null && ` · ${Math.round(a.confidence * 100)}%`}
                </p>
                <p className="break-words">{a.reason}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>
      <Evidence ticket={ticket} auth={auth} onDone={onDone} />
      <Actions ticket={ticket} auth={auth} onDone={onDone} />
    </section>
  );
}
