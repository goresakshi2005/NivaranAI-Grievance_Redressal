import { useState } from "react";
import HealthBanner from "../shared/HealthBanner";
import { LANGUAGES, strings, type Language } from "../shared/i18n";
import Chat from "./Chat";
import { storage } from "./storage";
import Tracker from "./Tracker";

// Language picker, chat with draft confirmation, ticket number and tracker. M8 adds voice, why-card and dispute.
export default function CitizenApp() {
  const [language, setLanguage] = useState<Language | null>(storage.language);
  const [view, setView] = useState<"chat" | "tracker">("chat");
  const [created, setCreated] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  if (!language)
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 bg-slate-50 p-6">
        <h1 className="text-center text-3xl font-semibold text-teal-800">Nivaran AI</h1>
        <p className="text-center text-slate-600">{LANGUAGES.map((l) => strings[l.code].chooseLanguage).join(" · ")}</p>
        {LANGUAGES.map((l) => (
          <button
            key={l.code}
            lang={l.code}
            className="rounded-xl border border-teal-700 bg-white px-4 py-4 text-lg font-medium text-teal-800"
            onClick={() => {
              storage.setLanguage(l.code);
              setLanguage(l.code);
            }}
          >
            {l.name}
          </button>
        ))}
      </main>
    );

  const t = strings[language];
  const tab = (name: typeof view, label: string) => (
    <button
      aria-current={view === name ? "page" : undefined}
      className={`border-b-2 pb-2 ${view === name ? "border-teal-700 font-medium text-teal-800" : "border-transparent text-slate-600"}`}
      onClick={() => {
        setView(name);
        setSelected(null);
      }}
    >
      {label}
    </button>
  );
  return (
    <div className="flex min-h-screen flex-col bg-slate-50" lang={language}>
      <HealthBanner citizenText={t.aiOff} />
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col px-4">
        <header className="border-b border-slate-200 pt-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h1 className="text-xl font-semibold text-teal-800">Nivaran AI</h1>
              <p className="text-sm text-slate-600">{t.tagline}</p>
            </div>
            <button className="shrink-0 text-sm text-teal-800 underline" onClick={() => setLanguage(null)}>
              {t.changeLanguage}
            </button>
          </div>
          <nav className="mt-3 flex gap-6 text-sm">
            {tab("chat", t.fileComplaint)}
            {tab("tracker", t.myComplaints)}
          </nav>
        </header>
        {view === "tracker" && <Tracker {...{ language, t, selected }} onSelect={setSelected} />}
        {view === "chat" && created && (
          <section className="my-auto space-y-4 py-8 text-center">
            <h2 className="text-xl font-semibold">{t.createdTitle}</h2>
            <p className="text-slate-600">{t.createdNumber}</p>
            <p data-testid="ticket-id" className="text-4xl font-bold tracking-wide text-teal-800">{created}</p>
            <p className="text-slate-600">{t.createdNote}</p>
            <button
              data-testid="track"
              className="w-full rounded-lg bg-teal-700 px-4 py-3 font-medium text-white"
              onClick={() => {
                setSelected(created);
                setView("tracker");
                setCreated(null);
              }}
            >
              {t.track}
            </button>
            <button className="w-full rounded-lg border border-teal-700 px-4 py-3 font-medium text-teal-800" onClick={() => setCreated(null)}>
              {t.newComplaint}
            </button>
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
