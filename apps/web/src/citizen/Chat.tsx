import { Bot, ClipboardCheck, Eye, MessageSquareText, SendHorizontal } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, type DraftEdits, type MessageReply } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
import { Button, Notice } from "../ui/kit";
import DraftCard from "./DraftCard";
import Recorder, { canRecord } from "./Recorder";
import { storage } from "./storage";

type Bubble = { from: "citizen" | "assistant"; text: string };
type Session = { citizenId: string; sessionId: string; talukas: string[] };

async function openSession(language: Language): Promise<Session> {
  const start = async (citizenId: string) => {
    const s = await api.createSession(citizenId, language);
    return { citizenId, sessionId: s.session_id, talukas: s.talukas };
  };
  const known = storage.citizenId();
  if (known) {
    try {
      return await start(known);
    } catch (e) {
      // The remembered id no longer exists (database was reset): register again.
      if (!(e instanceof ApiError && e.status === 401)) throw e;
    }
  }
  const { citizen_id } = await api.createCitizen(language);
  storage.setCitizenId(citizen_id);
  return start(citizen_id);
}

type Props = { language: Language; t: Strings; onCreated: (ticket: { ticket_id: string; status: string }) => void };

export default function Chat({ language, t, onCreated }: Props) {
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<MessageReply | null>(null);
  const [replyNo, setReplyNo] = useState(0);
  const [talukas, setTalukas] = useState<string[]>([]);
  const [busy, setBusy] = useState<"message" | "voice" | "confirm" | null>(null);
  const [checking, setChecking] = useState(false); // the text box holds a transcript the citizen should check
  const [error, setError] = useState<string | null>(null);
  const [voice, setVoice] = useState(false);
  // Opened with the first message, so simply visiting the page creates nothing.
  const session = useRef<Session | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.health().then((h) => setVoice(h.stt === "ok" && canRecord()), () => {});
  }, []);

  useEffect(() => {
    if (bubbles.length) end.current?.scrollIntoView({ behavior: "smooth" });
  }, [bubbles, reply, error, checking]);

  function show(r: MessageReply, s: Session) {
    setTalukas(s.talukas);
    setReply(r);
    setReplyNo((n) => n + 1);
    setBubbles((b) => [
      ...b,
      { from: "citizen", text: r.transcript },
      { from: "assistant", text: r.clarifying_question ?? r.draft.confirmation_summary },
    ]);
    setText("");
    setChecking(false);
  }

  async function sendRecording(recording: Blob) {
    setBusy("voice");
    setError(null);
    try {
      const s = (session.current ??= await openSession(language));
      const r = await api.sendRecording(s.citizenId, s.sessionId, recording);
      if (r.needs_transcript_check) {
        setText(r.transcript);
        setChecking(true);
      } else show(r, s);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? t.tooMany : e instanceof ApiError && e.status === 422 ? t.voiceUnclear : t.voiceFailed);
    } finally {
      setBusy(null);
    }
  }

  async function send(message: string) {
    if (!message || busy) return;
    setBusy("message");
    setError(null);
    try {
      const s = (session.current ??= await openSession(language));
      show(await api.sendMessage(s.citizenId, s.sessionId, message, checking ? "voice" : "text"), s);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? t.tooMany : t.errorNetwork); // the text stays in the box
    } finally {
      setBusy(null);
    }
  }

  async function confirm(edits: DraftEdits) {
    const s = session.current;
    if (!s || busy) return;
    setBusy("confirm");
    setError(null);
    try {
      onCreated(await api.confirm(s.citizenId, s.sessionId, edits));
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? t.tooMany : t.errorConfirm);
      setBusy(null);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(text.trim());
  }

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex-1 space-y-4 py-5" aria-live="polite">
        {bubbles.length === 0 && <HowItWorks t={t} />}
        <BubbleView from="assistant" text={t.greeting} />
        {bubbles.map((b, i) => (
          <BubbleView key={i} {...b} />
        ))}
        {(busy === "message" || busy === "voice") && <Working text={busy === "voice" ? t.listening : t.thinking} />}
        {checking && !busy && <Notice tone="warn" role="status">{t.heardRight}</Notice>}
        {reply && !reply.needs_clarification && busy !== "message" && busy !== "voice" && (
          <DraftCard
            key={replyNo}
            reply={reply}
            talukas={talukas}
            busy={busy !== null}
            t={t}
            onConfirm={confirm}
            onDescriptionChange={(d) => void send(d)}
          />
        )}
        {error && <Notice>{error}</Notice>}
        <div ref={end} />
      </div>
      <form onSubmit={submit} className="sticky bottom-0 -mx-4 border-t border-line bg-canvas px-4 py-3">
        <div className="flex items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 shadow-card focus-within:border-brand">
          <textarea
            aria-label={t.placeholder}
            className="min-h-11 flex-1 resize-none bg-transparent px-2 py-2 outline-none placeholder:text-faint"
            rows={2}
            maxLength={4000}
            placeholder={t.placeholder}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          {voice && <Recorder t={t} disabled={busy !== null} onRecording={(r) => void sendRecording(r)} onBlocked={() => setError(t.micBlocked)} />}
          <Button type="submit" variant="primary" aria-label={t.send} className="!min-h-11 !rounded-xl" disabled={busy !== null || !text.trim()}>
            <span className="hidden sm:inline">{t.send}</span>
            <SendHorizontal className="size-4" aria-hidden />
          </Button>
        </div>
      </form>
    </div>
  );
}

function HowItWorks({ t }: { t: Strings }) {
  const steps = [
    [MessageSquareText, t.how1],
    [ClipboardCheck, t.how2],
    [Eye, t.how3],
  ] as const;
  return (
    <section aria-label={t.howTitle} className="rounded-2xl bg-brand-soft p-4">
      <h2 className="text-sm font-semibold text-brand-text">{t.howTitle}</h2>
      <ol className="mt-3 grid gap-3 sm:grid-cols-3">
        {steps.map(([Icon, text], i) => (
          <li key={i} className="flex items-start gap-3 sm:flex-col sm:gap-2">
            <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-surface text-brand-text shadow-card">
              <Icon className="size-5" aria-hidden />
            </span>
            <span className="text-sm leading-snug text-ink">
              <span className="font-semibold text-brand-text">{i + 1}. </span>
              {text}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

const Avatar = () => (
  <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-full bg-brand-soft text-brand-text" aria-hidden>
    <Bot className="size-4" />
  </span>
);

function Working({ text }: { text: string }) {
  return (
    <div className="flex items-start gap-2">
      <Avatar />
      <p className="flex items-center gap-2 rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-2.5 text-sm text-muted">
        <span className="flex gap-1" aria-hidden>
          {[0, 1, 2].map((i) => (
            <span key={i} className="size-1.5 animate-dot rounded-full bg-faint" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </span>
        {text}
      </p>
    </div>
  );
}

function BubbleView({ from, text }: Bubble) {
  if (from === "citizen")
    return (
      <div className="flex animate-rise justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-brand px-4 py-2.5 text-on-brand">{text}</p>
      </div>
    );
  return (
    <div className="flex animate-rise items-start gap-2">
      <Avatar />
      <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-2.5 shadow-card">{text}</p>
    </div>
  );
}
