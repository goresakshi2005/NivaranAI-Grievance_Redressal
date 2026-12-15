import { useState } from "react";
import type { Detail } from "./api";
import { Chip, label } from "./QueueTable";

/** Read-only view of one ticket. M4 adds officer actions; M9 the full review packet. */
export default function TicketPanel({ ticket, onClose }: { ticket: Detail; onClose: () => void }) {
  const [showOriginal, setShowOriginal] = useState(false);
  const c = ticket.citizen;
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 text-sm" aria-label={ticket.ticket_id}>
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">{ticket.ticket_id}</h2>
        <button className="text-teal-800 underline" onClick={onClose}>Close</button>
      </div>
      <div className="mt-3 grid gap-6 md:grid-cols-2">
        <div className="space-y-3">
          <div>
            <h3 className="font-medium">Summary <span className="font-normal text-slate-500">(AI-generated, may contain mistakes)</span></h3>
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
          <p>Citizen: {typeof c === "string" ? c : [c.display_name, c.phone, c.email].filter(Boolean).join(", ") || "no contact details given"}</p>
          <p>Mood: {ticket.sentiment}. Urgency: {ticket.urgency}.</p>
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
                  {new Date(a.ts).toLocaleString("en-IN")} · {label(a.actor_type)} · {label(a.action)}
                  {a.confidence !== null && ` · ${Math.round(a.confidence * 100)}%`}
                </p>
                <p className="break-words">{a.reason}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
