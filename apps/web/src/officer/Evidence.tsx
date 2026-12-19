import { useState } from "react";
import { Button, Notice, SectionTitle } from "../ui/kit";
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

  return (
    <div className="mt-4 space-y-4 text-sm">
      <div className="rounded-xl border border-line p-4">
        <SectionTitle>Duplicate group</SectionTitle>
        {incident && incident.count > 1 ? (
          <div className="mt-1 space-y-2">
            <p>{incident.title}: {incident.count} tickets ({incident.id}). Each keeps its own number and status.</p>
            <p className="text-muted">{incident.confirmed ? "Confirmed by an officer." : "Grouped automatically, not yet confirmed."}</p>
            <div className="flex gap-2">
              {!incident.confirmed && <Button size="sm" disabled={busy} onClick={() => void act("confirm_incident")}>Confirm group</Button>}
              <Button size="sm" disabled={busy} onClick={() => void act("unlink_incident")}>Not the same problem</Button>
            </div>
          </div>
        ) : (
          <p className="mt-1 text-muted">No similar open tickets.</p>
        )}
        {error && <Notice className="mt-2">{error}</Notice>}
      </div>
      <div className="rounded-xl border border-line p-4">
        <SectionTitle note="(demo history, supporting evidence only)">Similar past cases</SectionTitle>
        {evidence ? (
          <p className="mt-1 break-words">
            {evidence.summary} <span className="text-faint">(AI-generated, {evidence.confidence} confidence{evidence.typical_resolution_days !== null && `, usually about ${evidence.typical_resolution_days} days`})</span>
          </p>
        ) : (
          <p className="mt-1 text-muted">No AI summary available.</p>
        )}
        {cases.length > 0 && (
          <details className="mt-2" open>
            <summary className="font-medium text-brand-text">Show {cases.length} cases</summary>
            <ul className="mt-2 space-y-2">
              {cases.map((c) => (
                <li key={c.grievance_id} className="rounded-lg bg-raised p-3">
                  <p><strong>{c.grievance_id}</strong> · {c.subcategory}{c.similarity !== null && ` · ${Math.round(c.similarity * 100)}% similar`}</p>
                  <p>{c.complaint_text}</p>
                  <p className="text-muted">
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
