import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "@fontsource-variable/inter";
import "@fontsource-variable/noto-sans-devanagari";
import "./index.css";
import { applyTheme } from "./ui/theme";
import CitizenApp from "./citizen/CitizenApp";
import OfficerApp from "./officer/OfficerApp";
import PublicStats from "./public/PublicStats";

applyTheme(); // before the first paint, so a dark-theme reader never sees a white flash

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/citizen" replace />} />
        <Route path="/citizen/*" element={<CitizenApp />} />
        <Route path="/officer/*" element={<OfficerApp />} />
        <Route path="/public" element={<PublicStats />} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
