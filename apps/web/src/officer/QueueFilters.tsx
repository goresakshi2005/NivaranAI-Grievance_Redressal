import { useEffect, useState } from "react";
import { api } from "../shared/api";
import type { QueueFilter } from "./api";
import { label } from "../ui/status";

const STATUSES = ["SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED_PENDING_CONFIRMATION", "REOPENED", "CLOSED", "REJECTED"];

export default function QueueFilters({ filter, onChange }: { filter: QueueFilter; onChange: (f: QueueFilter) => void }) {
  const [departments, setDepartments] = useState<[string, string][]>([]);
  useEffect(() => {
    api.departments().then((rows) => setDepartments(rows.map((d) => [String(d.department_id), String(d.department_name)])), () => {});
  }, []);
  const select = (name: string, key: keyof QueueFilter, options: [string, string][]) => (
    <label className="block">
      <span className="block text-xs font-medium text-muted">{name}</span>
      <select className="mt-1 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5" value={filter[key]} onChange={(e) => onChange({ ...filter, [key]: e.target.value })}>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  );
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-3 text-sm">
      {select("Lane", "route", [["", "All"], ["human", "Human"], ["auto", "Auto"]])}
      {select("Status", "status", [["", "All open"], ...STATUSES.map((s): [string, string] => [s, label(s)])])}
      {select("Priority", "priority", [["", "All"], ...["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((p): [string, string] => [p, p])])}
      {select("Department", "department_id", [["", "All"], ...departments])}
      {select("Order", "sort", [["priority", "Highest priority"], ["oldest", "Oldest first"], ["newest", "Newest first"]])}
    </div>
  );
}
