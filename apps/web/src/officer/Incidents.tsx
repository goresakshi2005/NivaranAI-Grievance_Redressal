import { usePolling } from "../shared/usePolling";
import { review } from "./api";
import { Badge, Card, EmptyState } from "../ui/kit";
import { label, PriorityChip, StatusPill } from "../ui/status";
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
      {data?.length === 0 && <EmptyState>No incidents yet.</EmptyState>}
      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map((i) => (
          <Card key={i.display_id} className="p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{i.title}</h2>
              <Badge tone={i.status === "OPEN" ? "brand" : "neutral"}>{label(i.status)}</Badge>
            </div>
            <p className="mt-1 text-muted">
              {i.display_id} · {i.ticket_count === 1 ? "1 ticket" : `${i.ticket_count} tickets`}
              {i.ticket_count > 1 && (i.confirmed_by_officer ? " · confirmed by an officer" : " · grouped automatically")}
              {i.sensitive && " · sensitive, officers only"}
            </p>
            <ul className="mt-3 divide-y divide-line">
              {i.tickets.map((t) => (
                <li key={t.ticket_id} className="py-2">
                  <p className="flex flex-wrap items-center gap-2">
                    <strong className="font-mono">{t.ticket_id}</strong>
                    <PriorityChip priority={t.priority_label} />
                    <StatusPill status={t.status} />
                    {t.similarity !== null && <span className="text-faint">{Math.round(t.similarity * 100)}% similar</span>}
                  </p>
                  <p className="mt-1 break-words text-muted">{t.summary}</p>
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
    </div>
  );
}
