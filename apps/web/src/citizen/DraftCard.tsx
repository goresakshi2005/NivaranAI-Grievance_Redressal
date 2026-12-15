import { useState } from "react";
import type { DraftEdits, MessageReply, Urgency } from "../shared/api";
import { LANGUAGES, type Language, type Strings } from "../shared/i18n";

type Props = {
  reply: MessageReply;
  talukas: string[];
  busy: boolean;
  t: Strings;
  onConfirm: (edits: DraftEdits) => void;
  /** The description is re-read by the intake agent, so its English and redacted versions stay in step. */
  onDescriptionChange: (text: string) => void;
};

const field = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2";

/** Editable draft (spec 12.1). Nothing is filed until Confirm. Mount with a new `key` for each reply. */
export default function DraftCard({ reply, talukas, busy, t, onConfirm, onDescriptionChange }: Props) {
  const { draft } = reply;
  const [description, setDescription] = useState(draft.description_original);
  const [edits, setEdits] = useState<DraftEdits>({
    category_guess: draft.category_guess,
    taluka: draft.taluka,
    locality: draft.locality,
    urgency: draft.urgency,
    language: draft.language,
  });
  const set = (change: Partial<DraftEdits>) => setEdits((e) => ({ ...e, ...change }));
  const descriptionChanged = description.trim() !== draft.description_original.trim();

  return (
    <section className="rounded-2xl border border-teal-200 bg-white p-4 shadow-sm" aria-label={t.draftTitle}>
      <h2 className="text-lg font-semibold">{t.draftTitle}</h2>
      {!reply.llm_unavailable && <p className="mb-3 text-xs text-slate-500">{t.aiNote}</p>}

      <div className="space-y-3 text-sm">
        <label className="block">
          {t.description}
          <textarea className={field} rows={4} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="block">
          {t.category}
          <input className={field} maxLength={200} value={edits.category_guess} onChange={(e) => set({ category_guess: e.target.value })} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            {t.taluka}
            <select className={field} value={edits.taluka ?? ""} onChange={(e) => set({ taluka: e.target.value || null })}>
              <option value="">{t.notSelected}</option>
              {talukas.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <label className="block">
            {t.locality}
            <input className={field} maxLength={200} value={edits.locality ?? ""} onChange={(e) => set({ locality: e.target.value || null })} />
          </label>
          <label className="block">
            {t.urgency}
            <select className={field} value={edits.urgency} onChange={(e) => set({ urgency: e.target.value as Urgency })}>
              {(["low", "medium", "high"] as const).map((u) => (
                <option key={u} value={u}>
                  {t[u]}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            {t.language}
            <select className={field} value={edits.language} onChange={(e) => set({ language: e.target.value as Language })}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {reply.similar_open_count > 0 && (
        <p className="mt-3 rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-900">{t.similarNote.replace("{count}", String(reply.similar_open_count))}</p>
      )}
      {reply.needs_clarification && <p className="mt-3 text-sm text-amber-800">{t.needsDetails}</p>}
      {descriptionChanged && (
        <div className="mt-3 space-y-2">
          <p className="text-sm text-amber-800">{t.updateHint}</p>
          <button
            type="button"
            className="w-full rounded-lg border border-teal-700 px-4 py-2 font-medium text-teal-800 disabled:opacity-50"
            disabled={busy || !description.trim()}
            onClick={() => onDescriptionChange(description.trim())}
          >
            {t.updateDraft}
          </button>
        </div>
      )}
      <button
        type="button"
        data-testid="confirm"
        className="mt-4 w-full rounded-lg bg-teal-700 px-4 py-3 font-medium text-white disabled:bg-slate-300"
        disabled={busy || reply.needs_clarification || descriptionChanged}
        onClick={() => onConfirm(edits)}
      >
        {busy ? t.submitting : t.confirm}
      </button>
    </section>
  );
}
