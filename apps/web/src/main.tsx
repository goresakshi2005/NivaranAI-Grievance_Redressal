import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./index.css";
import CitizenApp from "./citizen/CitizenApp";
import OfficerApp from "./officer/OfficerApp";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/citizen" replace />} />
        <Route path="/citizen/*" element={<CitizenApp />} />
        <Route path="/officer/*" element={<OfficerApp />} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
