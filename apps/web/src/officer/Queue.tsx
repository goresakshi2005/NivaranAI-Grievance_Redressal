import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../shared/api";
import { usePolling } from "../shared/usePolling";
import { review, token } from "./api";
import QueueTable from "./QueueTable";
import TicketPanel from "./TicketPanel";

export default function Queue() {
  const [auth, setAuth] = useState(token.get);
  const [refused, setRefused] = useState(false);
  const signedOut = () => {
    token.set("");
    setAuth("");
    setRefused(true);
  };
  return auth ? <SignedIn auth={auth} onRefused={signedOut} /> : <SignIn refused={refused} onToken={setAuth} />;
}

const Alert = ({ children }: { children: string }) => <p role="alert" className="rounded-lg bg-red-100 px-3 py-2 text-sm text-red-800">{children}</p>;

function SignIn({ refused, onToken }: { refused: boolean; onToken: (v: string) => void }) {
  const [typed, setTyped] = useState("");
  function submit(e: FormEvent) {
    e.preventDefault();
    token.set(typed.trim());
    onToken(typed.trim());
  }
  return (
    <form onSubmit={submit} className="max-w-sm space-y-3 rounded-lg border border-slate-200 bg-white p-4">
      <label className="block text-sm">
        Officer token <span className="text-slate-500">(OFFICER_API_TOKEN in .env)</span>
        <input type="password" autoComplete="off" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" value={typed} onChange={(e) => setTyped(e.target.value)} />
      </label>
      {refused && <Alert>That token was not accepted.</Alert>}
      <button className="rounded-lg bg-teal-700 px-4 py-2 font-medium text-white disabled:bg-slate-300" disabled={!typed.trim()}>Open queue</button>
    </form>
  );
}

function SignedIn({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [route, setRoute] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const queue = usePolling(`queue:${route}`, () => review.queue(auth, route));
  const detail = usePolling(selected, () => review.detail(auth, selected!));
  const unauthorized = queue.error instanceof ApiError && queue.error.status === 401;

  useEffect(() => {
    if (unauthorized) onRefused();
  }, [unauthorized, onRefused]);

  return (
    <div className="space-y-4">
      <label className="block text-sm">
        Route{" "}
        <select className="rounded border border-slate-300 bg-white px-2 py-1" value={route} onChange={(e) => setRoute(e.target.value)}>
          <option value="">All</option>
          <option value="human">Human</option>
          <option value="auto">Auto</option>
        </select>
      </label>
      {(queue.error !== null || detail.error !== null) && !unauthorized && <Alert>Could not load. Trying again.</Alert>}
      {detail.data && detail.data.ticket_id === selected && (
        <TicketPanel
          key={selected}
          ticket={detail.data}
          auth={auth}
          onClose={() => setSelected(null)}
          onDone={async () => {
            await Promise.all([queue.refresh(), detail.refresh()]);
          }}
        />
      )}
      {queue.data ? <QueueTable tickets={queue.data} selected={selected} onSelect={setSelected} /> : queue.error === null && <p className="text-slate-600">Loading…</p>}
    </div>
  );
}
