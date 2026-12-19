import { useState } from "react";
import { usePolling } from "../shared/usePolling";
import { review, type QueueFilter } from "./api";
import QueueFilters from "./QueueFilters";
import QueueTable from "./QueueTable";
import TicketPanel from "./TicketPanel";
import { Skeleton } from "../ui/kit";
import WithToken, { Alert, useRefusal } from "./WithToken";

export default function Queue() {
  return <WithToken>{(auth, onRefused) => <SignedIn auth={auth} onRefused={onRefused} />}</WithToken>;
}

function SignedIn({ auth, onRefused }: { auth: string; onRefused: () => void }) {
  const [filter, setFilter] = useState<QueueFilter>({ route: "", status: "", department_id: "", priority: "", sort: "priority" });
  const [selected, setSelected] = useState<string | null>(null);
  const queue = usePolling(`queue:${JSON.stringify(filter)}`, () => review.queue(auth, filter));
  const detail = usePolling(selected, () => review.detail(auth, selected!));
  const unauthorized = useRefusal(queue.error, onRefused);

  return (
    <div className="space-y-4">
      <QueueFilters filter={filter} onChange={setFilter} />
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
      {queue.data ? <QueueTable tickets={queue.data} selected={selected} onSelect={setSelected} /> : queue.error === null && <Skeleton rows={6} />}
    </div>
  );
}
