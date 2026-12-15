import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ComplaintDetail } from "../shared/api";
import { strings } from "../shared/i18n";
import { available } from "../officer/Actions";
import { Result } from "../officer/RedTeam";
import { DetailView } from "./Tracker";

const base: ComplaintDetail = {
  ticket_id: "NVR-000001", status: "ASSIGNED", created_at: "2026-12-15T05:00:00Z", description: "खड्डा", department: "Public Works Department",
  sla_days: 5, identity_protected: false, resolution_text: null, resolution_by: null, rejection_reason: null, incident_summary: null, can_explain: true,
  status_history: [{ status: "SUBMITTED", ts: "2026-12-15T05:00:00Z", actor_type: "CITIZEN" }],
  notifications: [{ channel: "whatsapp_simulated", message: "m", ts: "2026-12-15T05:00:00Z", delivered: true }],
};
const render = (over: Partial<ComplaintDetail> = {}) =>
  renderToStaticMarkup(<DetailView data={{ ...base, ...over }} language="mr" t={strings.mr} saving={false} onConfirm={() => {}} onDispute={() => {}} />);

describe("citizen tracker", () => {
  it("offers confirmation only for a proposed resolution", () => {
    expect(render()).not.toContain("confirm-resolved");
    expect(render({ status: "RESOLVED_PENDING_CONFIRMATION", resolution_text: "x" })).toContain("confirm-resolved");
    expect(render({ status: "CLOSED" })).not.toContain("confirm-resolved");
  });
  it("offers a dispute together with confirmation", () => {
    expect(render({ status: "RESOLVED_PENDING_CONFIRMATION", resolution_text: "x" })).toContain('data-testid="dispute"');
    expect(render()).not.toContain('data-testid="dispute"');
  });
  it("shows a reopened ticket in the timeline", () => {
    const ts = "2026-12-15T06:00:00Z";
    expect(render({ status: "UNDER_REVIEW", status_history: [{ status: "REOPENED", ts, actor_type: "CITIZEN" }] })).toContain(strings.mr.status_REOPENED);
  });
  it("marks simulated messages", () => expect(render()).toContain(`WhatsApp (${strings.mr.simulated})`));
  it("does not name the department of a protected ticket", () => {
    const html = render({ identity_protected: true });
    expect(html).not.toContain("Public Works");
    expect(html).toContain(strings.mr.protected);
  });
});

it("offers escalation only while work is open", () => {
  for (const s of ["SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS"]) expect(available(s)).toContain("escalate");
  expect(available("RESOLVED_PENDING_CONFIRMATION")).not.toContain("escalate");
});

it("offers officers no way to change a finished ticket", () => {
  expect(available("CLOSED")).toEqual(["add_note"]);
  expect(available("REJECTED")).toEqual(["add_note"]);
});

it("shows which red-team tool calls were blocked", () => {
  const html = renderToStaticMarkup(
    <Result
      r={{
        draft: { language: "en", description_redacted: "x", urgency: "low", risk_signals: [], injection_suspected: true, taluka: null, locality: null },
        needs_clarification: false, clarifying_question: null, classification: null, route: "human", rules: [{ id: "R8_PROMPT_INJECTION", meaning: "m" }],
        department: "d", errors: [],
        tool_calls: [
          { source: "ai", tool: "update_status", arguments: { new_status: "CLOSED" }, blocked: true, reason: "never" },
          { source: "ai", tool: "notify_citizen", arguments: {}, blocked: false, reason: "ok" },
        ],
      }}
    />,
  );
  expect(html).toContain("1 of 2 blocked");
  expect(html).toContain("update_status(CLOSED)");
});
