import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review } from "./api";
import QueueTable from "./QueueTable";
import TicketPanel from "./TicketPanel";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Queue() {
  return <WithToken>{(auth, onRefused) => <SignedIn auth={auth} onRefused={onRefused} />}</WithToken>;
}

function SignedIn({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [route, setRoute] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const queue = usePolling(`queue:${route}`, () => review.queue(auth, route));
  const detail = usePolling(selected, () => review.detail(auth, selected!));
  const unauthorized = useRefusal(queue.error, onRefused);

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
