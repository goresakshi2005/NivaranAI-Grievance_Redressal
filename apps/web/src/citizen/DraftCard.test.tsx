import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { MessageReply } from "../shared/api";
import { strings } from "../shared/i18n";
import DraftCard from "./DraftCard";

const reply: MessageReply = {
  transcript: "x",
  needs_transcript_check: false,
  draft: {
    language: "mr", description_original: "खड्डा", category_guess: "Pothole", taluka: "Nanded", locality: "Vazirabad",
    urgency: "high", confirmation_summary: "",
  },
  needs_clarification: false,
  clarifying_question: null,
  similar_open_count: 0,
  llm_unavailable: false,
};

const render = (over: Partial<MessageReply> = {}, busy = false) =>
  renderToStaticMarkup(
    <DraftCard reply={{ ...reply, ...over }} talukas={["Loha", "Nanded"]} busy={busy} t={strings.mr} onConfirm={() => {}} onDescriptionChange={() => {}} />,
  );
const confirmDisabled = (html: string) => /<button[^>]*data-testid="confirm"[^>]*>/.exec(html)![0].includes("disabled=\"\"");

describe("DraftCard", () => {
  it("allows Confirm on a complete draft", () => expect(confirmDisabled(render())).toBe(false));
  it("disables Confirm while details are missing", () => expect(confirmDisabled(render({ needs_clarification: true }))).toBe(true));
  it("disables Confirm while busy", () => expect(confirmDisabled(render({}, true))).toBe(true));
  it("mentions similar complaints without blocking Confirm", () => {
    const html = render({ similar_open_count: 2 });
    expect(html).toContain(strings.mr.similarNote.replace("{count}", "2"));
    expect(confirmDisabled(html)).toBe(false);
    expect(render()).not.toContain("similar-note");
  });
  it("labels AI text, and not the fallback draft", () => {
    expect(render()).toContain(strings.mr.aiNote);
    expect(render({ llm_unavailable: true })).not.toContain(strings.mr.aiNote);
  });
});

it("has every string in all three languages", () => {
  const keys = Object.keys(strings.en).sort();
  expect(Object.keys(strings.hi).sort()).toEqual(keys);
  expect(Object.keys(strings.mr).sort()).toEqual(keys);
});
