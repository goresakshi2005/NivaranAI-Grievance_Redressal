import HealthBanner from "../shared/HealthBanner";

// M0 placeholder. M2 adds the chat, draft card and confirmation; M4 the tracker; M8 why-card and dispute.
export default function CitizenApp() {
  return (
    <div className="min-h-screen bg-slate-50">
      <HealthBanner />
      <main className="max-w-md mx-auto p-6">
        <h1 className="text-2xl font-semibold">Nivaran AI</h1>
        <p className="text-slate-600 mt-2">Citizen app — intake chat arrives in milestone M2.</p>
      </main>
    </div>
  );
}
