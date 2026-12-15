import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, type DraftEdits, type MessageReply } from "../shared/api";
import type { Language, Strings } from "../shared/i18n";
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
      setError(e instanceof ApiError && e.status === 422 ? t.voiceUnclear : t.voiceFailed);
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
    } catch {
      setError(t.errorNetwork); // the text stays in the box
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
    } catch {
      setError(t.errorConfirm);
      setBusy(null);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(text.trim());
  }

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex-1 space-y-3 py-4" aria-live="polite">
        <BubbleView from="assistant" text={t.greeting} />
        {bubbles.map((b, i) => (
          <BubbleView key={i} {...b} />
        ))}
        {busy === "message" && <p className="text-sm text-slate-500">{t.thinking}</p>}
        {busy === "voice" && <p className="text-sm text-slate-500">{t.listening}</p>}
        {checking && !busy && <p role="status" className="rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">{t.heardRight}</p>}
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
        {error && (
          <p role="alert" className="rounded-lg bg-red-100 px-3 py-2 text-sm text-red-800">
            {error}
          </p>
        )}
        <div ref={end} />
      </div>
      <form onSubmit={submit} className="sticky bottom-0 flex gap-2 bg-slate-50 py-3">
        <textarea
          aria-label={t.placeholder}
          className="flex-1 resize-none rounded-xl border border-slate-300 bg-white px-3 py-2"
          rows={2}
          maxLength={4000}
          placeholder={t.placeholder}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        {voice && <Recorder t={t} disabled={busy !== null} onRecording={(r) => void sendRecording(r)} onBlocked={() => setError(t.micBlocked)} />}
        <button className="rounded-xl bg-teal-700 px-4 font-medium text-white disabled:bg-slate-300" disabled={busy !== null || !text.trim()}>
          {t.send}
        </button>
      </form>
    </div>
  );
}

function BubbleView({ from, text }: Bubble) {
  const mine = from === "citizen";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <p className={`max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-4 py-2 ${mine ? "bg-teal-700 text-white" : "border border-slate-200 bg-white"}`}>{text}</p>
    </div>
  );
}
