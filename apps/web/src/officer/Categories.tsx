import { useEffect, useState } from "react";
import { api } from "../shared/api";

/** The category master with its policy flags, read live from the API (spec 21.2). */
export default function Categories() {
  const [cats, setCats] = useState<Record<string, unknown>[]>([]);
  useEffect(() => {
    api.categories().then(setCats).catch(() => setCats([]));
  }, []);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm bg-white border">
        <thead className="bg-slate-100">
          <tr>
            {["category_id", "category", "subcategory", "responsible_department_id", "sla_days", "sensitive", "identity_hiding", "auto_resolution_allowed", "default_priority"].map((h) => (
              <th key={h} className="text-left px-2 py-1 border-b">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cats.map((c) => (
            <tr key={String(c.category_id)} className={c.sensitive ? "bg-rose-50" : ""}>
              <td className="px-2 py-1 border-b">{String(c.category_id)}</td>
              <td className="px-2 py-1 border-b">{String(c.category)}</td>
              <td className="px-2 py-1 border-b">{String(c.subcategory)}</td>
              <td className="px-2 py-1 border-b">{String(c.responsible_department_id)}</td>
              <td className="px-2 py-1 border-b">{String(c.sla_days)}</td>
              <td className="px-2 py-1 border-b">{String(c.sensitive)}</td>
              <td className="px-2 py-1 border-b">{String(c.identity_hiding)}</td>
              <td className="px-2 py-1 border-b">{String(c.auto_resolution_allowed)}</td>
              <td className="px-2 py-1 border-b">{String(c.default_priority)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
