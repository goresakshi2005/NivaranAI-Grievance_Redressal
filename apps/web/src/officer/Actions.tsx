import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { Button, INPUT, Notice } from "../ui/kit";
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
  close_unconfirmed: "Close: citizen did not answer",
};

const TEXT: Partial<Record<Kind, string>> = {
  resolve: "Resolution (shown to the citizen)",
  reject: "Reason (shown to the citizen)",
  escalate: "Reason (sent to the department, no names or phone numbers)",
  add_note: "Note (officers only)",
  close_unconfirmed: "Why it is being closed (kept in the audit log)",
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
  // Offered only once the citizen was reminded and has still not answered. The API checks the same thing.
  if (ticket.can_close_unconfirmed) actions.push("close_unconfirmed");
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

  return (
    <div className="text-sm">
      <div className="flex flex-wrap gap-2">
        {actions.map((kind) => (
          <Button key={kind} size="sm" disabled={busy} selected={current === kind} aria-pressed={current === kind} onClick={() => start(kind)}>
            {LABEL[kind]}
          </Button>
        ))}
        {ticket.demo_mode && ["ASSIGNED", "IN_PROGRESS"].includes(ticket.status) && (
          <Button
            data-testid="simulate"
            size="sm"
            disabled={busy}
            onClick={() => void run(() => review.simulateComplete(auth, ticket.ticket_id).then(() => ({})))}
            className="!border-dashed !border-info-text !text-info-text"
          >
            Demo: department completes work
          </Button>
        )}
      </div>
      {message && <Notice tone="warn" className="mt-3">{message}</Notice>}
      {current && (
        <div className="mt-3 max-w-xl animate-rise space-y-3 rounded-xl border border-line bg-surface p-4">
          {current === "approve_assignment" && (
            <p>
              Assign to <strong>{ticket.department?.name ?? "no department yet: use Change department first"}</strong> and send a mock work order.
            </p>
          )}
          {needsChoice && (
            <label className="block font-medium text-muted">
              {current === "set_priority" ? "Priority" : "New department (you approve it afterwards)"}
              <select className={INPUT} value={choice} onChange={(e) => setChoice(e.target.value)}>
                <option value="">Choose…</option>
                {current === "set_priority"
                  ? PRIORITIES.map((p) => <option key={p}>{p}</option>)
                  : departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          )}
          {textLabel && (
            <label className="block font-medium text-muted">
              {textLabel}
              <textarea className={INPUT} rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          <div className="flex gap-2">
            <Button
              data-testid="submit-action"
              variant={current === "reject" ? "danger" : "primary"}
              busy={busy}
              disabled={busy || !ready || (current === "approve_assignment" && !ticket.department)}
              onClick={submit}
            >
              {busy ? "Working…" : LABEL[current]}
            </Button>
            <Button variant="ghost" onClick={() => setOpen(null)}>Cancel</Button>
          </div>
        </div>
      )}
    </div>
  );
}
