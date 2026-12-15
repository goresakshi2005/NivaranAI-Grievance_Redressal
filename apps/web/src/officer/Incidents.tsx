import { usePolling } from "../shared/usePolling";
import { review } from "./api";
import { Chip, label, PRIORITY } from "./QueueTable";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Incidents() {
  return <WithToken>{(auth, onRefused) => <List auth={auth} onRefused={onRefused} />}</WithToken>;
}

/** Tickets about one problem, each with its own status (spec 12.2). */
function List({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const { data, error } = usePolling("incidents", () => review.incidents(auth));
  const refused = useRefusal(error, onRefused);
  return (
    <div className="space-y-4">
      {error !== null && !refused && <Alert>Could not load. Trying again.</Alert>}
      {data?.length === 0 && <p className="rounded-lg border border-slate-200 bg-white p-6 text-slate-600">No incidents yet.</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map((i) => (
          <section key={i.display_id} className="rounded-lg border border-slate-200 bg-white p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{i.title}</h2>
              <Chip className={i.status === "OPEN" ? "bg-teal-100 text-teal-900" : undefined}>{label(i.status)}</Chip>
            </div>
            <p className="mt-1 text-slate-600">
              {i.display_id} · {i.ticket_count === 1 ? "1 ticket" : `${i.ticket_count} tickets`}
              {i.ticket_count > 1 && (i.confirmed_by_officer ? " · confirmed by an officer" : " · grouped automatically")}
              {i.sensitive && " · sensitive, officers only"}
            </p>
            <ul className="mt-3 divide-y divide-slate-100">
              {i.tickets.map((t) => (
                <li key={t.ticket_id} className="py-2">
                  <p className="flex flex-wrap items-center gap-2">
                    <strong>{t.ticket_id}</strong>
                    <Chip className={PRIORITY[t.priority_label]}>{t.priority_label}</Chip>
                    <span>{label(t.status)}</span>
                    {t.similarity !== null && <span className="text-slate-500">{Math.round(t.similarity * 100)}% similar</span>}
                  </p>
                  <p className="mt-1 break-words text-slate-700">{t.summary}</p>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
