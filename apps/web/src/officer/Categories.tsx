import { useEffect, useState } from "react";
import { api } from "../shared/api";
import { Badge, DataTable, TD, TR } from "../ui/kit";
import { PriorityChip } from "../ui/status";

const flag = (value: unknown, yes: "danger" | "violet" | "ok") => (value ? <Badge tone={yes}>Yes</Badge> : <span className="text-faint">No</span>);

/** The category master with its policy flags, read live from the API (spec 21.2). */
export default function Categories() {
  const [cats, setCats] = useState<Record<string, unknown>[]>([]);
  useEffect(() => {
    api.categories().then(setCats).catch(() => setCats([]));
  }, []);
  return (
    <DataTable columns={["Id", "Category", "Subcategory", "Department", "SLA days", "Sensitive", "Identity hidden", "Auto resolution", "Default priority"]}>
      {cats.map((c) => (
        <tr key={String(c.category_id)} className={`${TR} ${c.sensitive ? "bg-danger-soft/40" : ""}`}>
          <td className={`${TD} font-mono`}>{String(c.category_id)}</td>
          <td className={TD}>{String(c.category)}</td>
          <td className={TD}>{String(c.subcategory)}</td>
          <td className={`${TD} font-mono`}>{String(c.responsible_department_id)}</td>
          <td className={`${TD} tabular-nums`}>{String(c.sla_days)}</td>
          <td className={TD}>{flag(c.sensitive, "danger")}</td>
          <td className={TD}>{flag(c.identity_hiding, "violet")}</td>
          <td className={TD}>{flag(c.auto_resolution_allowed, "ok")}</td>
          <td className={TD}><PriorityChip priority={String(c.default_priority)} /></td>
        </tr>
      ))}
    </DataTable>
  );
}
