import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { stateAt } from "../officer/TimeTravel";
import type { AuditRow } from "../officer/api";
import type { Progress } from "../shared/api";
import { strings } from "../shared/i18n";
import Pipeline from "../ui/Pipeline";
import { ticketFromLink } from "./CitizenApp";
import { itemsFor } from "./Processing";
import { trackLink } from "./TrackQr";

const t = strings.mr;
const open: Progress = {
  ticket_id: "NVR-000001", entry: "new", finished: true, restricted: false,
  steps: [
    { key: "understand", state: "done", ok: true, rules: [], facts: { category: "Pothole" } },
    { key: "policy", state: "done", ok: true, rules: ["R_AUTO_OK"], facts: { route: "auto" } },
    { key: "recall", state: "done", ok: true, rules: [], facts: { cases: 5 } },
    { key: "duplicates", state: "done", ok: true, rules: [], facts: { linked: false } },
    { key: "act", state: "done", ok: true, rules: [], facts: { route: "auto", department: "Public Works Department" } },
  ],
};
const restricted: Progress = { ...open, restricted: true, steps: open.steps.map(({ key, state }) => ({ key, state })) };

describe("live steps after filing", () => {
  it("shows the facts of an ordinary complaint in the citizen's language", () => {
    const items = itemsFor(open, t);
    expect(items.map((i) => i.title)).toEqual([t.stepUnderstand, t.stepPolicy, t.stepRecall, t.stepDuplicates, t.stepAct]);
    expect(items[0].detail).toContain("Pothole");
    expect(items[1].detail).toBe(t.factAuto);
    expect(items[2].detail).toContain("5");
    expect(items[4].detail).toContain("Public Works Department");
  });
  it("shows step names only for a protected complaint", () => {
    const items = itemsFor(restricted, t);
    expect(items.every((i) => i.state === "done" && i.detail === null)).toBe(true);
    expect(renderToStaticMarkup(<Pipeline items={items} />)).not.toContain("R1_SENSITIVE");
  });
  it("reveals finished steps one at a time, in order", () => {
    expect(itemsFor(open, t, 0).map((i) => i.state)).toEqual(["running", "waiting", "waiting", "waiting", "waiting"]);
    expect(itemsFor(open, t, 2).map((i) => i.state)).toEqual(["done", "done", "running", "waiting", "waiting"]);
    expect(itemsFor(open, t, 2)[2].detail).toBeNull();
  });
  it("says so when a step was handed to an officer", () => {
    const failed: Progress = { ...open, steps: [{ ...open.steps[0], ok: false }, ...open.steps.slice(1)] };
    expect(itemsFor(failed, t)[0].detail).toBe(t.stepHandedOver);
  });
  it("marks each step with its state", () => {
    const html = renderToStaticMarkup(<Pipeline items={itemsFor(open, t, 1)} />);
    expect(html).toContain('data-step="policy" data-state="running"');
    expect(html).not.toContain("R_AUTO_OK"); // the citizen view carries no rule ids
  });
});

describe("tracker link", () => {
  it("holds the ticket number and nothing else", () => {
    expect(trackLink("NVR-000042", "https://example.test")).toBe("https://example.test/citizen?track=NVR-000042");
  });
  it("accepts only a ticket number", () => {
    expect(ticketFromLink("?track=nvr-000042")).toBe("NVR-000042");
    expect(ticketFromLink("?track=<script>")).toBeNull();
    expect(ticketFromLink("?track=NVR-12")).toBeNull();
    expect(ticketFromLink("")).toBeNull();
  });
});

const row = (audit_id: number, minute: number, step: string, output: Record<string, unknown> | null = null): AuditRow => ({
  audit_id, ticket_id: "NVR-000001", ts: `2026-12-15T05:${String(minute).padStart(2, "0")}:00Z`, actor_type: "AI_SYSTEM", actor_id: "x",
  model: null, step, action: step, confidence: null, rule_id: null, reason: "r", output,
});
const ts = (minute: number) => `2026-12-15T05:${String(minute).padStart(2, "0")}:00Z`;
const ticket = {
  audit: [
    row(1, 0, "citizen:confirm"),
    row(2, 1, "tool:assign_department", { assignee: "PWD Duty Officer" }),
    row(3, 2, "decide", { priority: "HIGH" }),
    row(4, 10, "officer:set_priority", { from: "HIGH", to: "CRITICAL" }),
    row(5, 20, "citizen:dispute"),
  ],
  status_history: [{ to_status: "SUBMITTED", ts: ts(0) }, { to_status: "ASSIGNED", ts: ts(1) }, { to_status: "REOPENED", ts: ts(20) }],
  escalations: [{ id: 1, kind: "sla_risk", level: 1, reason: "late", ts: ts(15) }],
};

describe("ticket time-travel", () => {
  it("rebuilds the ticket at each moment", () => {
    expect(stateAt(ticket, 0)).toEqual({ status: "SUBMITTED", priority: null, assignee: null, escalation_level: 0 });
    expect(stateAt(ticket, 2)).toEqual({ status: "ASSIGNED", priority: "HIGH", assignee: "PWD Duty Officer", escalation_level: 0 });
    expect(stateAt(ticket, 3).priority).toBe("CRITICAL");
    expect(stateAt(ticket, 4)).toEqual({ status: "REOPENED", priority: "CRITICAL", assignee: null, escalation_level: 1 });
  });
});
