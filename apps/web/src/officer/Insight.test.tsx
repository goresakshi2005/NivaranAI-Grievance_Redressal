import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { costText, Figures, type PublicCost, type PublicFigures } from "../public/PublicStats";
import { strings } from "../shared/i18n";
import { heatStep, percent, RankedBars } from "../ui/charts";
import { topRows } from "./Analytics";
import type { HeatGrid, Overview } from "./api";
import { Grid } from "./Hotspots";
import { View as OverviewView } from "./Overview";

const html = (node: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);

describe("chart helpers", () => {
  it("puts a count on one of five steps and leaves zero empty", () => {
    expect([0, 1, 2, 5, 9, 10].map((n) => heatStep(n, 10))).toEqual([0, 1, 1, 3, 5, 5]);
    expect(heatStep(3, 0)).toBe(0);
    expect(heatStep(1, 1)).toBe(5);
  });
  it("folds the tail of a long list into one row", () => {
    const rows = Array.from({ length: 11 }, (_, i) => ({ name: `Kind ${i}`, count: 11 - i }));
    const shown = topRows(rows);
    expect(shown).toHaveLength(9);
    expect(shown[8]).toEqual({ name: "Other (3 kinds)", value: 6 });
    expect(topRows(rows.slice(0, 3))).toHaveLength(3);
  });
  it("shows a dash for a share that is not known", () => {
    expect([percent(null), percent(0), percent(0.756)]).toEqual(["–", "0%", "76%"]);
  });
  it("draws one bar per row with its value", () => {
    const out = html(<RankedBars rows={[{ name: "Roads", value: 4 }, { name: "Water", value: 2 }]} unit="complaints" />);
    expect(out.match(/<li/g)).toHaveLength(2);
    expect(out).toContain("Roads: 4 complaints");
  });
});

const grid: HeatGrid = {
  talukas: ["Loha", "Nanded"],
  categories: [{ category_id: "C003", name: "Pipeline leakage", open: 7 }, { category_id: "C001", name: "Potholes", open: 1 }],
  cells: [
    { taluka: "Nanded", category_id: "C003", count: 7, ticket_ids: ["NVR-000007"], incidents: ["INC-1"] },
    { taluka: "Loha", category_id: "C001", count: 1, ticket_ids: ["NVR-000001"], incidents: [] },
  ],
  max: 7,
  left_out: { protected: 5, no_place_or_category: 1 },
};

describe("heat grid", () => {
  it("has a cell for each place and kind with open complaints, and says what is left out", () => {
    const out = html(<Grid data={grid} />);
    expect(out.match(/data-cell=/g)).toHaveLength(2);
    expect(out).toContain('title="Nanded, Pipeline leakage: 7 open"');
    expect(out).toContain("var(--heat-5)");
    expect(out).toContain("6 open complaints are not in the grid: 5 in protected categories, 1 with no category or place yet.");
  });
  it("says so when there is nothing to show", () => {
    expect(html(<Grid data={{ ...grid, categories: [], cells: [], max: 0 }} />)).toContain("No open complaints with a place and a category.");
  });
});

const overview: Overview = {
  tiles: { new_today: 4, open: 18, waiting_for_officer: 5, high_risk: 3, overdue: 1, awaiting_confirmation: 0 },
  at_risk: [{ ticket_id: "NVR-000010", department: "Water Supply Department", status: "ASSIGNED", risk_score: 0.91, risk_label: "HIGH", sla_used: 0.8, overdue: false, escalation_level: 1 }],
  insights: [{ id: 1, kind: "surge", scope: {}, title: "Unusual rise: Pipeline leakage in Nanded", body: "7 complaints in the last 72 hours.", made_by: "SCHEDULER", created_at: "2026-12-19T10:00:00Z" }],
};

describe("overview", () => {
  it("shows the six counts, the notes and the tickets at risk", () => {
    const out = html(<OverviewView data={overview} onDismiss={() => {}} />);
    for (const label of ["New today", "Open", "Waiting for an officer", "High delay risk", "Overdue", "Unanswered resolutions"]) expect(out).toContain(label);
    expect(out).toContain('data-kind="surge"');
    expect(out).toContain("NVR-000010");
  });
});

const figures: PublicFigures = {
  small_cell_min: 3,
  totals: { received: 20, open: 18, closed: null },
  median_resolve_days: null, on_time_share: null, decided_by_ai_share: 0.75, reopen_rate: null,
  by_department: [{ department: "Water Supply Department", received: 9, on_time_share: null }],
  by_taluka: [{ taluka: "Nanded", received: 12 }],
  withheld: { departments: 0, talukas: 1 },
};
const cost: PublicCost = { model: "m", complaints: 19, avg_input_tokens: 1948, avg_output_tokens: 541, avg_calls: 3, avg_cost_usd: null, avg_cost_inr: null };

describe("public figures", () => {
  it("marks a withheld figure instead of showing it, in the reader's language", () => {
    for (const language of ["en", "hi", "mr"] as const) {
      const t = strings[language];
      const out = html(<Figures data={figures} cost={cost} t={t} />);
      expect(out).toContain(t.pubWithheld.replace("{n}", "3"));
      expect(out).toContain(t.pubPrivacy.replace("{n}", "3"));
      expect(out).toContain("75%");
    }
  });
  it("shows tokens always and an amount only when a price is set", () => {
    const t = strings.en;
    expect(costText(cost, t)).toContain("1,948 tokens read and 541 tokens written, in 3 AI calls.");
    expect(costText(cost, t)).toContain(t.pubCostUnset);
    expect(costText({ ...cost, avg_cost_usd: 0.0004 }, t)).toContain("$0.0004");
    expect(costText({ ...cost, avg_cost_usd: 0.0004, avg_cost_inr: 0.03 }, t)).toContain("₹0.03");
    expect(costText({ ...cost, avg_input_tokens: null }, t)).toBeNull();
  });
});
