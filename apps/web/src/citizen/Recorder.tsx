import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Strings } from "../shared/i18n";

const MAX_SECONDS = 30;
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"]; // Safari records mp4

export const canRecord = () => typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

type Props = { t: Strings; disabled: boolean; onRecording: (recording: Blob) => void; onBlocked: () => void };

/** Press to speak, press again to stop. Stops by itself after 30 seconds (spec 12.1). */
export default function Recorder({ t, disabled, onRecording, onBlocked }: Props) {
  const [left, setLeft] = useState<number | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const starting = useRef(false);
  const gone = useRef(false);

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true; // leaving the page throws the recording away and frees the microphone
      recorder.current?.stop();
    };
  }, []);

  const recording = left !== null;
  useEffect(() => {
    if (!recording) return;
    const timer = setInterval(() => setLeft((n) => (n === null ? n : n - 1)), 1000);
    return () => clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    if (left !== null && left <= 0) recorder.current?.stop();
  }, [left]);

  async function start() {
    if (starting.current) return;
    starting.current = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (gone.current) return stream.getTracks().forEach((track) => track.stop());
      const r = new MediaRecorder(stream, { mimeType: TYPES.find((type) => MediaRecorder.isTypeSupported(type)) });
      const parts: Blob[] = [];
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        recorder.current = null;
        if (gone.current) return;
        setLeft(null);
        onRecording(new Blob(parts, { type: r.mimeType }));
      };
      recorder.current = r;
      r.start();
      setLeft(MAX_SECONDS);
    } catch {
      onBlocked();
    } finally {
      starting.current = false;
    }
  }

  return (
    <button
      type="button"
      data-testid="record"
      aria-pressed={recording}
      aria-label={recording ? t.stop : t.record}
      title={recording ? t.stop : t.record}
      disabled={disabled}
      onClick={() => (recording ? recorder.current?.stop() : void start())}
      className={`relative inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
        recording ? "bg-danger text-white" : "border border-line-strong bg-surface text-brand-text hover:bg-brand-soft"
      }`}
    >
      {recording && <span className="absolute inset-0 animate-ping rounded-xl bg-danger opacity-30" aria-hidden />}
      {recording ? <Square className="relative size-4 fill-current" aria-hidden /> : <Mic className="size-5" aria-hidden />}
      <span className="relative">
        {recording ? t.stop : <span className="hidden sm:inline">{t.record}</span>}
        {recording && <span className="block text-xs font-normal tabular-nums">{t.secondsLeft.replace("{n}", String(left))}</span>}
      </span>
    </button>
  );
}
