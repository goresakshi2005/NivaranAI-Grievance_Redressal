import { useState } from "react";
import { api, type ComplaintDetail, type TicketStatus, type WhyCard } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
import { usePolling } from "../shared/usePolling";
import { storage } from "./storage";

const LOCALE: Record<Language, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

const COLOUR: Partial<Record<TicketStatus, string>> = {
  RESOLVED_PENDING_CONFIRMATION: "bg-amber-100 text-amber-900",
  CLOSED: "bg-slate-200 text-slate-800",
  REJECTED: "bg-red-100 text-red-900",
};

function Status({ status, t }: { status: TicketStatus; t: Strings }) {
  return <span className={`inline-block rounded-full px-3 py-1 text-sm ${COLOUR[status] ?? "bg-teal-100 text-teal-900"}`}>{t[`status_${status}`]}</span>;
}

type Props = { language: Language; t: Strings; selected: string | null; onSelect: (id: string | null) => void };

export default function Tracker({ language, t, selected, onSelect }: Props) {
  const citizenId = storage.citizenId();
  if (!citizenId) return <p className="py-8 text-center text-slate-600">{t.none}</p>;
  return selected ? (
    <Detail key={selected} {...{ citizenId, language, t }} id={selected} onBack={() => onSelect(null)} />
  ) : (
    <List {...{ citizenId, language, t, onSelect }} />
  );
}

const LoadError = ({ t }: { t: Strings }) => <p role="alert" className="rounded-lg bg-red-100 px-3 py-2 text-sm text-red-800">{t.loadError}</p>;

function List({ citizenId, language, t, onSelect }: { citizenId: string; language: Language; t: Strings; onSelect: (id: string) => void }) {
  const { data, error } = usePolling("list", () => api.complaints(citizenId));
  return (
    <div className="space-y-3 py-4">
      {error !== null && <LoadError t={t} />}
      {data?.length === 0 && <p className="py-8 text-center text-slate-600">{t.none}</p>}
      {data?.map((c) => (
        <button key={c.ticket_id} className="block w-full rounded-xl border border-slate-200 bg-white p-4 text-left" onClick={() => onSelect(c.ticket_id)}>
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-teal-800">{c.ticket_id}</span>
            <Status status={c.status} t={t} />
          </span>
          <span className="mt-2 line-clamp-2 break-words text-sm">{c.description}</span>
          <span className="mt-1 block text-xs text-slate-500">{new Date(c.created_at).toLocaleDateString(LOCALE[language])}</span>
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
    <div className="space-y-4 py-4">
      <button className="text-sm text-teal-800 underline" onClick={onBack}>{t.back}</button>
      {(error !== null || failed) && <LoadError t={t} />}
      {data && <DetailView {...{ data, language, t, saving }} onConfirm={() => void answer(() => api.confirmResolved(citizenId, id))}
          onDispute={(reason) => void answer(() => api.dispute(citizenId, id, reason))} />}
      {data?.can_explain && <Why key={`${data.status}:${data.status_history.length}`} load={() => api.why(citizenId, id)} t={t} />}
    </div>
  );
}

type ViewProps = { data: ComplaintDetail; language: Language; t: Strings; saving: boolean; onConfirm: () => void; onDispute: (reason: string) => void };

export function DetailView({ data, language, t, saving, onConfirm, onDispute }: ViewProps) {
  const when = (ts: string) => new Date(ts).toLocaleString(LOCALE[language], { dateStyle: "medium", timeStyle: "short" });
  const card = "rounded-2xl border border-slate-200 bg-white p-4";
  return (
    <>
      <section className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-semibold text-teal-800">{data.ticket_id}</h2>
          <Status status={data.status} t={t} />
        </div>
        <p className="mt-2 whitespace-pre-wrap break-words text-sm">{data.description}</p>
        {data.identity_protected ? (
          <p className="mt-3 text-sm text-slate-600">{t.protected}</p>
        ) : (
          data.department && (
            <p className="mt-3 text-sm text-slate-600">
              {t.department}: {data.department}
              {data.sla_days !== null && (<><br />{t.expectedDays}: {data.sla_days} {t.days}</>)}
            </p>
          )
        )}
        {data.incident_summary && <p className="mt-3 text-sm text-sky-900">{t.incidentNote.replace("{count}", String(data.incident_summary.ticket_count))}</p>}
        {data.status === "REJECTED" && data.rejection_reason && <p className="mt-3 break-words text-sm">{t.rejectedReason}: {data.rejection_reason}</p>}
      </section>

      {data.status === "RESOLVED_PENDING_CONFIRMATION" && (
        <section className="rounded-2xl border border-amber-300 bg-amber-50 p-4">
          <h3 className="text-lg font-semibold">{t.resolutionTitle}</h3>
          <p className="mt-1 break-words">{data.resolution_text}</p>
          <p className="mt-1 text-xs text-slate-600">{data.resolution_by === "AI_SYSTEM" ? t.proposedByAI : t.proposedByOfficer}</p>
          <button data-testid="confirm-resolved" className="mt-3 w-full rounded-lg bg-teal-700 px-4 py-3 font-medium text-white disabled:bg-slate-300" disabled={saving} onClick={onConfirm}>
            {saving ? t.confirming : t.confirmResolved}
          </button>
          <DisputeForm t={t} saving={saving} onDispute={onDispute} />
        </section>
      )}

      <section className={card}>
        <h3 className="font-semibold">{t.timeline}</h3>
        <ol className="mt-2 space-y-2 border-l-2 border-teal-200 pl-3 text-sm">
          {data.status_history.map((h, i) => (
            <li key={i}>
              {t[`status_${h.status}`]}
              <span className="block text-xs text-slate-500">{when(h.ts)}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className={card}>
        <h3 className="font-semibold">{t.messages}</h3>
        <ul className="mt-2 space-y-3 text-sm">
          {data.notifications.map((n, i) => (
            <li key={i}>
              {n.message}
              <span className="block text-xs text-slate-500">
                {when(n.ts)}
                {n.channel.startsWith("email") && " · ✉ Email"}
                {n.channel.startsWith("whatsapp") && " · 💬 WhatsApp"}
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
      <button data-testid="dispute" className="mt-2 w-full rounded-lg border border-slate-400 bg-white px-4 py-3 font-medium" disabled={saving} onClick={() => setOpen(true)}>
        {t.disputeButton}
      </button>
    );
  return (
    <div className="mt-3 space-y-2">
      <label className="block text-sm">
        {t.disputePrompt}
        <textarea data-testid="dispute-reason" className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2" rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="flex gap-3">
        <button data-testid="send-dispute" className="flex-1 rounded-lg bg-teal-700 px-4 py-2 font-medium text-white disabled:bg-slate-300" disabled={saving || reason.trim().length < 3} onClick={() => onDispute(reason.trim())}>
          {t.disputeSend}
        </button>
        <button className="px-2 underline" onClick={() => setOpen(false)}>{t.cancel}</button>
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
        <button data-testid="why" className="w-full rounded-lg border border-teal-700 bg-white px-4 py-3 font-medium text-teal-800" onClick={() => void show()}>{t.whyButton}</button>
        {card === "failed" && <p role="alert" className="mt-2 text-sm text-red-800">{t.whyFailed}</p>}
      </div>
    );
  return (
    <section data-testid="why-card" className="rounded-2xl border border-teal-200 bg-white p-4 text-sm" aria-live="polite">
      <h3 className="font-semibold">{t.whyButton}</h3>
      <p className="mt-2">{card === "loading" ? t.whyLoading : card.text}</p>
      {card !== "loading" && card.ai_generated && <p className="mt-2 text-xs text-slate-500">{t.aiNote}</p>}
    </section>
  );
}
