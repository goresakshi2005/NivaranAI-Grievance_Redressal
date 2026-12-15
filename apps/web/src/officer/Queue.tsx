import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../shared/api";
import { review, token, type Detail, type Packet } from "./api";
import QueueTable from "./QueueTable";
import TicketPanel from "./TicketPanel";

const POLL_MS = 3000;

export default function Queue() {
  const [auth, setAuth] = useState(token.get);
  const [typed, setTyped] = useState("");
  const [route, setRoute] = useState("");
  const [tickets, setTickets] = useState<Packet[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!auth) return;
    let live = true;
    const load = async () => {
      try {
        const [rows, one] = await Promise.all([review.queue(auth, route), selected ? review.detail(auth, selected) : null]);
        if (!live) return;
        setTickets(rows);
        setDetail(one);
        setError(null);
      } catch (e) {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) {
          token.set("");
          setAuth("");
          setError("That token was not accepted.");
        } else setError("Could not load the queue. Trying again.");
      }
    };
    void load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [auth, route, selected]);

  const message = error && <p role="alert" className="rounded-lg bg-red-100 px-3 py-2 text-sm text-red-800">{error}</p>;

  if (!auth) {
    const signIn = (e: FormEvent) => {
      e.preventDefault();
      token.set(typed.trim());
      setAuth(typed.trim());
      setError(null);
    };
    return (
      <form onSubmit={signIn} className="max-w-sm space-y-3 rounded-lg border border-slate-200 bg-white p-4">
        <label className="block text-sm">
          Officer token <span className="text-slate-500">(OFFICER_API_TOKEN in .env)</span>
          <input type="password" autoComplete="off" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" value={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>
        {message}
        <button className="rounded-lg bg-teal-700 px-4 py-2 font-medium text-white disabled:bg-slate-300" disabled={!typed.trim()}>Open queue</button>
      </form>
    );
  }
  return (
    <div className="space-y-4">
      <label className="text-sm">
        Route{" "}
        <select className="rounded border border-slate-300 bg-white px-2 py-1" value={route} onChange={(e) => setRoute(e.target.value)}>
          <option value="">All</option>
          <option value="human">Human</option>
          <option value="auto">Auto</option>
        </select>
      </label>
      {message}
      {detail && detail.ticket_id === selected && <TicketPanel key={selected} ticket={detail} onClose={() => setSelected(null)} />}
      {tickets ? <QueueTable tickets={tickets} selected={selected} onSelect={setSelected} /> : !error && <p className="text-slate-600">Loading…</p>}
    </div>
  );
}
