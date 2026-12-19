import { ClipboardCheck } from "lucide-react";
import { useState } from "react";
import type { DraftEdits, MessageReply, Urgency } from "../shared/api";
import { LANGUAGES, type Language, type Strings } from "../shared/i18n";
import { Button, Field, INPUT, Notice } from "../ui/kit";

type Props = {
  reply: MessageReply;
  talukas: string[];
  busy: boolean;
  t: Strings;
  onConfirm: (edits: DraftEdits) => void;
  /** The description is re-read by the intake agent, so its English and redacted versions stay in step. */
  onDescriptionChange: (text: string) => void;
};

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
    <section className="animate-rise overflow-hidden rounded-2xl border border-brand/40 bg-surface shadow-card" aria-label={t.draftTitle}>
      <div className="flex items-start gap-3 bg-brand-soft px-4 py-3">
        <ClipboardCheck className="mt-0.5 size-5 shrink-0 text-brand-text" aria-hidden />
        <div>
          <h2 className="text-base font-semibold text-ink">{t.draftTitle}</h2>
          {!reply.llm_unavailable && <p className="text-xs text-muted">{t.aiNote}</p>}
        </div>
      </div>

      <div className="space-y-3 p-4">
        <Field label={t.description}>
          <textarea className={INPUT} rows={4} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label={t.category}>
          <input className={INPUT} maxLength={200} value={edits.category_guess} onChange={(e) => set({ category_guess: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.taluka}>
            <select className={INPUT} value={edits.taluka ?? ""} onChange={(e) => set({ taluka: e.target.value || null })}>
              <option value="">{t.notSelected}</option>
              {talukas.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </Field>
          <Field label={t.locality}>
            <input className={INPUT} maxLength={200} value={edits.locality ?? ""} onChange={(e) => set({ locality: e.target.value || null })} />
          </Field>
          <Field label={t.urgency}>
            <select className={INPUT} value={edits.urgency} onChange={(e) => set({ urgency: e.target.value as Urgency })}>
              {(["low", "medium", "high"] as const).map((u) => (
                <option key={u} value={u}>
                  {t[u]}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t.language}>
            <select className={INPUT} value={edits.language} onChange={(e) => set({ language: e.target.value as Language })}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </Field>
        </div>

        {reply.similar_open_count > 0 && (
          <Notice tone="info" role="note" data-testid="similar-note">{t.similarNote.replace("{count}", String(reply.similar_open_count))}</Notice>
        )}
        {reply.needs_clarification && <Notice tone="warn" role="note">{t.needsDetails}</Notice>}
        {descriptionChanged && (
          <div className="space-y-2">
            <Notice tone="warn" role="note">{t.updateHint}</Notice>
            <Button block disabled={busy || !description.trim()} onClick={() => onDescriptionChange(description.trim())}>
              {t.updateDraft}
            </Button>
          </div>
        )}
        <Button
          data-testid="confirm"
          variant="primary"
          size="lg"
          block
          busy={busy}
          disabled={busy || reply.needs_clarification || descriptionChanged}
          onClick={() => onConfirm(edits)}
        >
          {busy ? t.submitting : t.confirm}
        </Button>
      </div>
    </section>
  );
}
