import { ArrowRight, CircleCheck, ClipboardCheck, Eye, Keyboard, MessageSquareText, Mic, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import HealthBanner from "../shared/HealthBanner";
import { api } from "../shared/api";
import { LANGUAGES, strings, type Language, type Strings } from "../shared/i18n";
import { Button, CARD, INPUT, Logo, ThemeSwitch } from "../ui/kit";
import Chat from "./Chat";
import Processing from "./Processing";
import { canRecord } from "./Recorder";
import TrackQr from "./TrackQr";
import { storage } from "./storage";
import Tracker from "./Tracker";

// Language picker, chat (typed or spoken) with draft confirmation, ticket number and tracker.
export default function CitizenApp() {
  const [language, setLanguage] = useState<Language | null>(storage.language);
  // A link from a QR code names one ticket: open the tracker on it.
  const [linked] = useState(() => ticketFromLink(window.location.search));
  const [view, setView] = useState<"home" | "chat" | "tracker">(linked ? "tracker" : "home");
  const [created, setCreated] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(linked);

  function choose(code: Language) {
    storage.setLanguage(code);
    setLanguage(code);
  }

  if (!language) return <Welcome onChoose={choose} />;

  const t = strings[language];
  const citizenId = storage.citizenId();
  const tab = (name: "chat" | "tracker", label: string) => (
    <button
      aria-current={view === name ? "page" : undefined}
      className={`-mb-px border-b-2 px-1 pb-2.5 text-sm transition-colors ${view === name ? "border-brand font-semibold text-brand-text" : "border-transparent text-muted hover:text-ink"}`}
      onClick={() => {
        setView(name);
        setSelected(null);
      }}
    >
      {label}
    </button>
  );
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink" lang={language}>
      <HealthBanner citizenText={t.aiOff} />
      <header className="sticky top-0 z-10 border-b border-line bg-surface">
        <div className="mx-auto w-full max-w-2xl px-4">
          <div className="flex items-center justify-between gap-3 py-3">
            <button className="min-w-0 text-left" onClick={() => setView("home")}><Logo tagline={t.tagline} /></button>
            <div className="flex shrink-0 items-center gap-1">
              <select
                aria-label={t.changeLanguage}
                className="rounded-lg border border-line-strong bg-surface px-2 py-1.5 text-sm"
                value={language}
                onChange={(e) => choose(e.target.value as Language)}
              >
                {LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>
                ))}
              </select>
              <ThemeSwitch label={t.theme} />
            </div>
          </div>
          <nav className="flex gap-6">
            {tab("chat", t.fileComplaint)}
            {tab("tracker", t.myComplaints)}
          </nav>
        </div>
      </header>
      <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col px-4">
        {view === "home" && (
          <Home
            t={t}
            onStart={() => setView("chat")}
            onTrack={(id) => {
              setSelected(id);
              setView("tracker");
            }}
          />
        )}
        {view === "tracker" && <Tracker {...{ language, t, selected }} onSelect={setSelected} />}
        {view === "chat" && created && (
          <section className={`${CARD} my-auto animate-rise space-y-4 p-6 text-center sm:p-8`}>
            <CircleCheck className="mx-auto size-14 text-brand" aria-hidden />
            <h2 className="text-2xl font-semibold">{t.createdTitle}</h2>
            <div className="rounded-xl bg-brand-soft px-4 py-5">
              <p className="text-sm text-muted">{t.createdNumber}</p>
              <p data-testid="ticket-id" className="mt-1 font-mono text-4xl font-bold tracking-wider text-brand-text">{created}</p>
            </div>
            <p className="text-muted">{t.createdNote}</p>
            {citizenId && <Processing citizenId={citizenId} ticketId={created} t={t} />}
            <TrackQr ticketId={created} t={t} />
            <div className="grid gap-3 sm:grid-cols-2">
              <Button
                data-testid="track"
                variant="primary"
                size="lg"
                onClick={() => {
                  setSelected(created);
                  setView("tracker");
                  setCreated(null);
                }}
              >
                {t.track} <ArrowRight className="size-4" aria-hidden />
              </Button>
              <Button size="lg" onClick={() => setCreated(null)}>{t.newComplaint}</Button>
            </div>
          </section>
        )}
        {/* Hidden, not removed, while the tracker is open: switching tabs must not lose a half-written complaint. */}
        {!created && (
          <div className={view === "chat" ? "flex flex-1 flex-col" : "hidden"}>
            <Chat language={language} t={t} onCreated={(ticket) => setCreated(ticket.ticket_id)} />
          </div>
        )}
      </main>
    </div>
  );
}

const TICKET = /^NVR-\d{6,}$/;

/** The ticket number in `?track=`, or null. Anything that is not a ticket number is ignored. */
export function ticketFromLink(search: string): string | null {
  const value = new URLSearchParams(search).get("track")?.trim().toUpperCase() ?? "";
  return TICKET.test(value) ? value : null;
}

/** The first screen once the language is known: what this is, how it works, and the two things one can do. */
function Home({ t, onStart, onTrack }: { t: Strings; onStart: () => void; onTrack: (id: string) => void }) {
  const [voice, setVoice] = useState(false);
  const [number, setNumber] = useState("");
  useEffect(() => {
    api.health().then((h) => setVoice(h.stt === "ok" && canRecord()), () => {});
  }, []);
  const id = number.trim().toUpperCase();
  const steps = [[MessageSquareText, t.how1], [ClipboardCheck, t.how2], [Eye, t.how3]] as const;
  return (
    <div className="animate-rise space-y-6 py-8" data-testid="home">
      <section className="space-y-3">
        <h1 className="text-3xl font-semibold leading-tight tracking-tight sm:text-4xl">{t.tagline}</h1>
        <p className="text-lg text-muted">{t.homePromise}</p>
        <div className="grid gap-3 pt-2 sm:grid-cols-2">
          {voice && (
            <Button data-testid="start-voice" variant="primary" size="lg" onClick={onStart}><Mic className="size-5" aria-hidden />{t.speakComplaint}</Button>
          )}
          <Button data-testid="start-text" variant={voice ? "secondary" : "primary"} size="lg" onClick={onStart}><Keyboard className="size-5" aria-hidden />{t.typeComplaint}</Button>
        </div>
      </section>
      <section aria-label={t.howTitle} className="rounded-2xl bg-brand-soft p-5">
        <h2 className="text-sm font-semibold text-brand-text">{t.howTitle}</h2>
        <ol className="mt-3 grid gap-4 sm:grid-cols-3">
          {steps.map(([Icon, text], i) => (
            <li key={i} className="flex items-start gap-3 sm:flex-col sm:gap-2">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-surface text-brand-text shadow-card"><Icon className="size-5" aria-hidden /></span>
              <span className="text-sm leading-snug"><span className="font-semibold text-brand-text">{i + 1}. </span>{text}</span>
            </li>
          ))}
        </ol>
      </section>
      <form
        className={`${CARD} p-5`}
        onSubmit={(e) => {
          e.preventDefault();
          if (TICKET.test(id)) onTrack(id);
        }}
      >
        <label className="block text-sm font-semibold" htmlFor="track-number">{t.trackTitle}</label>
        <div className="mt-2 flex gap-2">
          <input id="track-number" data-testid="track-number" className={`${INPUT} !mt-0 font-mono`} placeholder={t.trackPlaceholder} value={number} onChange={(e) => setNumber(e.target.value)} autoComplete="off" />
          <Button data-testid="track-go" type="submit" disabled={!TICKET.test(id)}><Search className="size-4" aria-hidden />{t.trackGo}</Button>
        </div>
      </form>
      <p className="text-center text-sm"><Link data-testid="public-link" className="text-brand-text underline underline-offset-2 hover:no-underline" to="/public">{t.publicLink}</Link></p>
    </div>
  );
}

/** First visit: nothing is known about the reader yet, so everything is shown in all three languages. */
function Welcome({ onChoose }: { onChoose: (code: Language) => void }) {
  return (
    <main className="grid min-h-screen bg-canvas text-ink lg:grid-cols-2">
      <section className="flex flex-col justify-between gap-10 bg-brand px-6 py-10 text-on-brand sm:px-12 lg:py-16">
        <span className="inline-flex items-center gap-3 text-2xl font-semibold tracking-tight">
          <span className="grid size-11 place-items-center rounded-2xl bg-on-brand/15" aria-hidden>
            <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 12.5 9.5 18 20 6.5" />
            </svg>
          </span>
          Nivaran AI
        </span>
        <div className="space-y-5">
          {LANGUAGES.map((l) => (
            <p key={l.code} lang={l.code} className="max-w-md text-xl font-medium leading-snug sm:text-2xl">{strings[l.code].tagline}</p>
          ))}
        </div>
        <span aria-hidden />
      </section>
      <section className="flex flex-col justify-center gap-4 px-6 py-10 sm:px-12">
        <div className="mx-auto w-full max-w-sm space-y-4">
          <h1 className="text-sm font-medium text-muted">{LANGUAGES.map((l) => strings[l.code].chooseLanguage).join(" · ")}</h1>
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              lang={l.code}
              className={`${CARD} group flex w-full items-center justify-between px-5 py-4 text-xl font-semibold transition-colors hover:border-brand hover:bg-brand-soft`}
              onClick={() => onChoose(l.code)}
            >
              {l.name}
              <ArrowRight className="size-5 text-faint transition-transform group-hover:translate-x-1 group-hover:text-brand-text" aria-hidden />
            </button>
          ))}
          <p className="flex items-center justify-between pt-4 text-sm">
            <Link className="text-brand-text underline underline-offset-2 hover:no-underline" to="/officer">{strings.en.forOfficers}</Link>
            <ThemeSwitch label={strings.en.theme} />
          </p>
        </div>
      </section>
    </main>
  );
}
