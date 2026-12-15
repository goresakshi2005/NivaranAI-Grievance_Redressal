import { useState } from "react";
import { review, type ActionBody, type Detail } from "./api";

type Props = { ticket: Detail; auth: string; onDone: () => Promise<void> };

/** Duplicate group and similar past cases: supporting evidence, never the decision. */
export default function Evidence({ ticket, auth, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { incident, evidence_summary: evidence, retrieved_cases: cases } = ticket;

  async function act(action: ActionBody["action"]) {
    setBusy(true);
    setError(null);
    try {
      await review.act(auth, ticket.ticket_id, { action });
    } catch (e) {
      setError(e instanceof Error ? e.message : "The action failed.");
    }
    await onDone();
    setBusy(false);
  }

  const button = "rounded-lg border border-slate-300 bg-white px-3 py-1 font-medium disabled:opacity-50";
  return (
    <div className="mt-4 grid gap-6 border-t border-slate-200 pt-4 md:grid-cols-2">
      <div>
        <h3 className="font-medium">Duplicate group</h3>
        {incident && incident.count > 1 ? (
          <div className="mt-1 space-y-2">
            <p>{incident.title}: {incident.count} tickets ({incident.id}). Each keeps its own number and status.</p>
            <p className="text-slate-600">{incident.confirmed ? "Confirmed by an officer." : "Grouped automatically, not yet confirmed."}</p>
            <div className="flex gap-2">
              {!incident.confirmed && <button className={button} disabled={busy} onClick={() => void act("confirm_incident")}>Confirm group</button>}
              <button className={button} disabled={busy} onClick={() => void act("unlink_incident")}>Not the same problem</button>
            </div>
          </div>
        ) : (
          <p className="mt-1 text-slate-600">No similar open tickets.</p>
        )}
        {error && <p role="alert" className="mt-2 text-red-800">{error}</p>}
      </div>
      <div>
        <h3 className="font-medium">Similar past cases <span className="font-normal text-slate-500">(demo history, supporting evidence only)</span></h3>
        {evidence ? (
          <p className="mt-1 break-words">
            {evidence.summary} <span className="text-slate-500">(AI-generated, {evidence.confidence} confidence{evidence.typical_resolution_days !== null && `, usually about ${evidence.typical_resolution_days} days`})</span>
          </p>
        ) : (
          <p className="mt-1 text-slate-600">No AI summary available.</p>
        )}
        {cases.length > 0 && (
          <details className="mt-2">
            <summary className="cursor-pointer text-teal-800">Show {cases.length} cases</summary>
            <ul className="mt-2 space-y-2">
              {cases.map((c) => (
                <li key={c.grievance_id} className="rounded bg-slate-50 p-2">
                  <p><strong>{c.grievance_id}</strong> · {c.subcategory}{c.similarity !== null && ` · ${Math.round(c.similarity * 100)}% similar`}</p>
                  <p>{c.complaint_text}</p>
                  <p className="text-slate-600">
                    {c.duration_days === null ? "Not resolved." : `Resolved in ${c.duration_days} days.`}
                    {c.resolution_text && ` ${c.resolution_text}`}
                    {c.citizen_feedback && ` Feedback: ${c.citizen_feedback}.`}
                  </p>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </div>
  );
}
