import { NavLink, Route, Routes } from "react-router-dom";
import HealthBanner from "../shared/HealthBanner";
import Categories from "./Categories";
import Incidents from "./Incidents";
import Queue from "./Queue";
import SlaBoard from "./SlaBoard";
import Traces from "./Traces";

const link = ({ isActive }: { isActive: boolean }) => `border-b-2 px-1 pb-1 ${isActive ? "border-teal-700 font-medium text-teal-800" : "border-transparent text-slate-600"}`;

// Queue with officer actions, incidents, SLA board and public traces. M9 adds the audit log and red-team panel.
export default function OfficerApp() {
  return (
    <div className="min-h-screen bg-slate-50">
      <HealthBanner />
      <main className="mx-auto max-w-7xl p-4 md:p-6">
        <h1 className="text-2xl font-semibold">Nivaran AI: officer console</h1>
        <nav className="my-4 flex gap-5">
          <NavLink to="/officer" end className={link}>Review queue</NavLink>
          <NavLink to="/officer/incidents" className={link}>Incidents</NavLink>
          <NavLink to="/officer/sla" className={link}>SLA board</NavLink>
          <NavLink to="/officer/traces" className={link}>Traces</NavLink>
          <NavLink to="/officer/categories" className={link}>Category policy</NavLink>
        </nav>
        <Routes>
          <Route index element={<Queue />} />
          <Route path="incidents" element={<Incidents />} />
          <Route path="sla" element={<SlaBoard />} />
          <Route path="traces" element={<Traces />} />
          <Route path="categories" element={<Categories />} />
        </Routes>
      </main>
    </div>
  );
}
