import { useState } from "react";
import HealthBanner from "../shared/HealthBanner";
import { LANGUAGES, strings, type Language } from "../shared/i18n";
import Chat from "./Chat";
import { storage } from "./storage";

type Ticket = { ticket_id: string; status: string };

// M2: language picker, chat, draft confirmation, ticket number. M4 adds the tracker; M8 voice, why-card, dispute.
export default function CitizenApp() {
  const [language, setLanguage] = useState<Language | null>(storage.language);
  const [ticket, setTicket] = useState<Ticket | null>(null);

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
  return (
    <div className="flex min-h-screen flex-col bg-slate-50" lang={language}>
      <HealthBanner citizenText={t.aiOff} />
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col px-4">
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 py-3">
          <div>
            <h1 className="text-xl font-semibold text-teal-800">Nivaran AI</h1>
            <p className="text-sm text-slate-600">{t.tagline}</p>
          </div>
          <button className="shrink-0 text-sm text-teal-800 underline" onClick={() => setLanguage(null)}>
            {t.changeLanguage}
          </button>
        </header>
        {ticket ? (
          <section className="my-auto space-y-4 py-8 text-center">
            <h2 className="text-xl font-semibold">{t.createdTitle}</h2>
            <p className="text-slate-600">{t.createdNumber}</p>
            <p data-testid="ticket-id" className="text-4xl font-bold tracking-wide text-teal-800">
              {ticket.ticket_id}
            </p>
            {ticket.status === "SUBMITTED" && (
              <p className="inline-block rounded-full bg-teal-100 px-3 py-1 text-sm text-teal-900">{t.status_SUBMITTED}</p>
            )}
            <p className="text-slate-600">{t.createdNote}</p>
            <button className="w-full rounded-lg border border-teal-700 px-4 py-3 font-medium text-teal-800" onClick={() => setTicket(null)}>
              {t.newComplaint}
            </button>
          </section>
        ) : (
          <Chat language={language} t={t} onCreated={setTicket} />
        )}
      </main>
    </div>
  );
}
