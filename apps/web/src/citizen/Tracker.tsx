import { ChevronLeft, Mail, MessageCircle } from "lucide-react";
import { useState } from "react";
import { api, ApiError, type ComplaintDetail, type TicketStatus, type WhyCard } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
import { usePolling } from "../shared/usePolling";
import { Button, CARD, INPUT, Notice } from "../ui/kit";
import { StatusPill } from "../ui/status";
import Stepper from "../ui/Stepper";
import { storage } from "./storage";
import TrackQr from "./TrackQr";

const LOCALE: Record<Language, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

function Status({ status, t }: { status: TicketStatus; t: Strings }) {
  return <StatusPill status={status} text={t[`status_${status}`]} />;
}

// The usual journey. A rejected or reopened ticket is off this path, so it shows its status alone.
const JOURNEY: TicketStatus[] = ["SUBMITTED", "ASSIGNED", "IN_PROGRESS", "RESOLVED_PENDING_CONFIRMATION", "CLOSED"];
const POSITION: Partial<Record<TicketStatus, number>> = { SUBMITTED: 0, UNDER_REVIEW: 1, ASSIGNED: 1, IN_PROGRESS: 2, RESOLVED_PENDING_CONFIRMATION: 3, CLOSED: 5 };

function Journey({ status, t }: { status: TicketStatus; t: Strings }) {
  const at = POSITION[status];
  if (at === undefined) return null;
  // With an officer and with the department share a step; say which one it is.
  const names = JOURNEY.map((step, i) => t[`status_${i === 1 && status === "UNDER_REVIEW" ? "UNDER_REVIEW" : step}`]);
  return <Stepper steps={names} current={at} />;
}

type Props = { language: Language; t: Strings; selected: string | null; onSelect: (id: string | null) => void };

export default function Tracker({ language, t, selected, onSelect }: Props) {
  const citizenId = storage.citizenId();
  // A link opened on another phone: this browser never filed anything, so it may not see the ticket.
  if (!citizenId) return <p className="py-10 text-center text-muted">{selected ? t.trackOtherDevice : t.none}</p>;
  return selected ? (
    <Detail key={selected} {...{ citizenId, language, t }} id={selected} onBack={() => onSelect(null)} />
  ) : (
    <List {...{ citizenId, language, t, onSelect }} />
  );
}

const LoadError = ({ t }: { t: Strings }) => <Notice>{t.loadError}</Notice>;

function List({ citizenId, language, t, onSelect }: { citizenId: string; language: Language; t: Strings; onSelect: (id: string) => void }) {
  const { data, error } = usePolling("list", () => api.complaints(citizenId));
  return (
    <div className="space-y-3 py-5">
      {error !== null && <LoadError t={t} />}
      {data?.length === 0 && <p className="py-10 text-center text-muted">{t.none}</p>}
      {data?.map((c) => (
        <button key={c.ticket_id} className={`${CARD} block w-full p-4 text-left transition-colors hover:border-brand`} onClick={() => onSelect(c.ticket_id)}>
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono font-semibold text-brand-text">{c.ticket_id}</span>
            <Status status={c.status} t={t} />
          </span>
          <span className="mt-2 line-clamp-2 break-words text-sm">{c.description}</span>
          <span className="mt-1 block text-xs text-faint">{new Date(c.created_at).toLocaleDateString(LOCALE[language])}</span>
        </button>
      ))}
    </div>
  );
}

function Detail({ citizenId, id, language, t, onBack }: { citizenId: string; id: string; language: Language; t: Strings; onBack: () => void }) {
  const { data, error, refresh } = usePolling(id, () => api.complaint(citizenId, id));
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  async function answer(task: () => Promise<unknown>) {
    setSaving(true);
    setFailed(false);
    try {
      await task();
    } catch {
      setFailed(true);
    }
    await refresh();
    setSaving(false);
  }

  return (
    <div className="space-y-4 py-5">
      <Button variant="ghost" size="sm" className="-ml-2" onClick={onBack}><ChevronLeft className="size-4" aria-hidden />{t.back}</Button>
      {error instanceof ApiError && error.status === 404 ? <Notice tone="warn" data-testid="not-yours">{t.trackOtherDevice}</Notice> : (error !== null || failed) && <LoadError t={t} />}
      {data && <DetailView {...{ data, language, t, saving }} onConfirm={() => void answer(() => api.confirmResolved(citizenId, id))}
          onDispute={(reason) => void answer(() => api.dispute(citizenId, id, reason))} />}
      {data && <section className={`${CARD} p-4`}><TrackQr ticketId={data.ticket_id} t={t} /></section>}
      {data?.can_explain && <Why key={`${data.status}:${data.status_history.length}`} load={() => api.why(citizenId, id)} t={t} />}
    </div>
  );
}

type ViewProps = { data: ComplaintDetail; language: Language; t: Strings; saving: boolean; onConfirm: () => void; onDispute: (reason: string) => void };

export function DetailView({ data, language, t, saving, onConfirm, onDispute }: ViewProps) {
  const when = (ts: string) => new Date(ts).toLocaleString(LOCALE[language], { dateStyle: "medium", timeStyle: "short" });
  const card = `${CARD} p-4`;
  return (
    <>
      <section className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-mono text-xl font-semibold text-brand-text">{data.ticket_id}</h2>
          <Status status={data.status} t={t} />
        </div>
        <div className="mt-4 empty:hidden"><Journey status={data.status} t={t} /></div>
        <p className="mt-4 whitespace-pre-wrap break-words text-sm">{data.description}</p>
        {data.identity_protected ? (
          <p className="mt-3 text-sm text-muted">{t.protected}</p>
        ) : (
          data.department && (
            <p className="mt-3 text-sm text-muted">
              {t.department}: {data.department}
              {data.sla_days !== null && (<><br />{t.expectedDays}: {data.sla_days} {t.days}</>)}
            </p>
          )
        )}
        {data.out_of_scope_suspected && <Notice tone="warn" role="note" className="mt-3">{t.outOfScope}</Notice>}
        {data.incident_summary && <p className="mt-3 rounded-lg bg-info-soft px-3 py-2 text-sm text-info-text">{t.incidentNote.replace("{count}", String(data.incident_summary.ticket_count))}</p>}
        {data.status === "REJECTED" && data.rejection_reason && <p className="mt-3 break-words text-sm">{t.rejectedReason}: {data.rejection_reason}</p>}
      </section>

      {data.status === "RESOLVED_PENDING_CONFIRMATION" && (
        <section className="animate-rise rounded-xl border border-warn-text/40 bg-warn-soft p-4 text-ink">
          <h3 className="text-lg font-semibold">{t.resolutionTitle}</h3>
          <p className="mt-1 break-words">{data.resolution_text}</p>
          <p className="mt-1 text-xs text-muted">{data.resolution_by === "AI_SYSTEM" ? t.proposedByAI : t.proposedByOfficer}</p>
          <Button data-testid="confirm-resolved" variant="primary" size="lg" block className="mt-3" disabled={saving} onClick={onConfirm}>
            {saving ? t.confirming : t.confirmResolved}
          </Button>
          <DisputeForm t={t} saving={saving} onDispute={onDispute} />
        </section>
      )}

      <section className={card}>
        <h3 className="font-semibold">{t.timeline}</h3>
        <ol className="mt-3 space-y-3 border-l-2 border-line pl-4 text-sm">
          {data.status_history.map((h, i) => (
            <li key={i} className="relative">
              <span className="absolute -left-[1.4rem] top-1 size-2.5 rounded-full bg-brand ring-4 ring-surface" aria-hidden />
              {t[`status_${h.status}`]}
              <span className="block text-xs text-faint">{when(h.ts)}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className={card}>
        <h3 className="font-semibold">{t.messages}</h3>
        <ul className="mt-3 space-y-3 text-sm">
          {data.notifications.map((n, i) => (
            <li key={i} className="rounded-lg bg-raised px-3 py-2">
              {n.message}
              <span className="block text-xs text-faint">
                {when(n.ts)}
                {n.channel.startsWith("email") && <> · <Mail className="inline size-3.5" aria-hidden /> Email</>}
                {n.channel.startsWith("whatsapp") && <> · <MessageCircle className="inline size-3.5" aria-hidden /> WhatsApp</>}
                {n.channel.endsWith("_simulated") && ` (${t.simulated})`}
                {!n.delivered && ` (${t.notDelivered})`}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function DisputeForm({ t, saving, onDispute }: { t: Strings; saving: boolean; onDispute: (reason: string) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!open)
    return (
      <Button data-testid="dispute" size="lg" block className="mt-2" disabled={saving} onClick={() => setOpen(true)}>
        {t.disputeButton}
      </Button>
    );
  return (
    <div className="mt-3 space-y-2">
      <label className="block text-sm">
        {t.disputePrompt}
        <textarea data-testid="dispute-reason" className={INPUT} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="flex gap-3">
        <Button data-testid="send-dispute" variant="primary" className="flex-1" disabled={saving || reason.trim().length < 3} onClick={() => onDispute(reason.trim())}>
          {t.disputeSend}
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>{t.cancel}</Button>
      </div>
    </div>
  );
}

/** Loaded only when asked for: the first time it may need an AI call. */
function Why({ load, t }: { load: () => Promise<WhyCard>; t: Strings }) {
  const [card, setCard] = useState<WhyCard | "loading" | "failed" | null>(null);
  async function show() {
    setCard("loading");
    try {
      setCard(await load());
    } catch {
      setCard("failed");
    }
  }
  if (card === null || card === "failed")
    return (
      <div>
        <Button data-testid="why" size="lg" block onClick={() => void show()}>{t.whyButton}</Button>
        {card === "failed" && <Notice className="mt-2">{t.whyFailed}</Notice>}
      </div>
    );
  return (
    <section data-testid="why-card" className="animate-rise rounded-xl border border-brand/40 bg-brand-soft p-4 text-sm" aria-live="polite">
      <h3 className="font-semibold">{t.whyButton}</h3>
      <p className="mt-2">{card === "loading" ? t.whyLoading : card.text}</p>
      {card !== "loading" && card.ai_generated && <p className="mt-2 text-xs text-muted">{t.aiNote}</p>}
    </section>
  );
}
