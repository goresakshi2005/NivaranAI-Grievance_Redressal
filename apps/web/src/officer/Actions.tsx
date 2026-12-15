import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { review, type ActionBody, type Detail } from "./api";

// Incident actions sit next to the incident itself, in TicketPanel.
type Kind = Exclude<ActionBody["action"], "confirm_incident" | "unlink_incident">;

const PRIORITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

/** Which actions the ticket's status allows. The API enforces the same rules; this only hides dead buttons. */
export function available(status: string): Kind[] {
  switch (status) {
    case "SUBMITTED":
      return ["approve_assignment", "override_department", "escalate", "reject", "set_priority", "add_note"];
    case "UNDER_REVIEW":
      return ["approve_assignment", "override_department", "resolve", "escalate", "reject", "set_priority", "add_note"];
    case "ASSIGNED":
    case "IN_PROGRESS":
      return ["resolve", "override_department", "escalate", "reject", "set_priority", "add_note"];
    case "RESOLVED_PENDING_CONFIRMATION":
      return ["set_priority", "add_note"];
    case "REOPENED": // normally for a second only, until the dispute has been processed
      return ["override_department", "escalate", "add_note"];
    default:
      return ["add_note"];
  }
}

const LABEL: Record<Kind, string> = {
  approve_assignment: "Approve assignment",
  override_department: "Change department",
  resolve: "Propose resolution",
  escalate: "Escalate",
  reject: "Reject",
  set_priority: "Set priority",
  add_note: "Add note",
};

const TEXT: Partial<Record<Kind, string>> = {
  resolve: "Resolution (shown to the citizen)",
  reject: "Reason (shown to the citizen)",
  escalate: "Reason (sent to the department, no names or phone numbers)",
  add_note: "Note (officers only)",
};

type Props = { ticket: Detail; auth: string; onDone: () => Promise<void> };

export default function Actions({ ticket, auth, onDone }: Props) {
  const [open, setOpen] = useState<Kind | null>(null);
  const [text, setText] = useState("");
  const [choice, setChoice] = useState("");
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => ({ id: String(d.department_id), name: String(d.department_name) }))), () => {});
  }, []);

  const actions = available(ticket.status).filter((kind) => kind !== "escalate" || ticket.sla.escalation_level < 2);
  // The status can change while a form is open (another officer, or the department).
  const current = open && actions.includes(open) ? open : null;
  const needsSummary = current === "approve_assignment" && ticket.needs_summary;
  const textLabel = needsSummary ? "Short summary for the department (no names or phone numbers)" : current && TEXT[current];
  const needsChoice = current === "override_department" || current === "set_priority";
  const ready = (!textLabel || text.trim()) && (!needsChoice || choice);

  function start(kind: Kind) {
    setOpen(kind);
    setText("");
    setChoice("");
    setMessage(null);
  }

  async function run(task: () => Promise<{ warning?: string | null }>) {
    setBusy(true);
    setMessage(null);
    try {
      const { warning } = await task();
      setMessage(warning ?? null);
      setOpen(null);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The action failed.");
    }
    await onDone();
    setBusy(false);
  }

  function submit() {
    if (!current) return;
    const body: ActionBody = { action: current };
    if (current === "override_department") body.department_id = choice;
    if (current === "set_priority") body.priority = choice;
    if (current === "resolve") body.resolution_text = text.trim();
    else if (textLabel) body.note = text.trim();
    void run(() => review.act(auth, ticket.ticket_id, body));
  }

  const field = "mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5";
  return (
    <div className="mt-4 border-t border-slate-200 pt-4">
      <div className="flex flex-wrap gap-2">
        {actions.map((kind) => (
          <button
            key={kind}
            disabled={busy}
            onClick={() => start(kind)}
            className={`rounded-lg border px-3 py-1.5 font-medium disabled:opacity-50 ${current === kind ? "border-teal-700 bg-teal-50 text-teal-900" : "border-slate-300 bg-white"}`}
          >
            {LABEL[kind]}
          </button>
        ))}
        {ticket.demo_mode && ["ASSIGNED", "IN_PROGRESS"].includes(ticket.status) && (
          <button
            data-testid="simulate"
            disabled={busy}
            onClick={() => void run(() => review.simulateComplete(auth, ticket.ticket_id).then(() => ({})))}
            className="rounded-lg border border-dashed border-sky-700 px-3 py-1.5 font-medium text-sky-900 disabled:opacity-50"
          >
            Demo: department completes work
          </button>
        )}
      </div>
      {message && <p role="alert" className="mt-3 rounded bg-amber-100 px-3 py-2 text-amber-950">{message}</p>}
      {current && (
        <div className="mt-3 max-w-xl space-y-3 rounded-lg bg-slate-50 p-3">
          {current === "approve_assignment" && (
            <p>
              Assign to <strong>{ticket.department?.name ?? "no department yet: use Change department first"}</strong> and send a mock work order.
            </p>
          )}
          {needsChoice && (
            <label className="block">
              {current === "set_priority" ? "Priority" : "New department (you approve it afterwards)"}
              <select className={field} value={choice} onChange={(e) => setChoice(e.target.value)}>
                <option value="">Choose…</option>
                {current === "set_priority"
                  ? PRIORITIES.map((p) => <option key={p}>{p}</option>)
                  : departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          )}
          {textLabel && (
            <label className="block">
              {textLabel}
              <textarea className={field} rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          <div className="flex gap-2">
            <button
              data-testid="submit-action"
              disabled={busy || !ready || (current === "approve_assignment" && !ticket.department)}
              onClick={submit}
              className={`rounded-lg px-4 py-1.5 font-medium text-white disabled:bg-slate-300 ${current === "reject" ? "bg-red-700" : "bg-teal-700"}`}
            >
              {busy ? "Working…" : LABEL[current]}
            </button>
            <button className="px-2 text-slate-700 underline" onClick={() => setOpen(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}
