// A session that has not adjourned carries no sine die (builds from 2026-12-13): its vitals say so in words.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { Vitals } from "../src/components/SessionEntry.tsx";

const vitals = (row: Record<string, string | null>) =>
  renderToStaticMarkup(
    createElement(
      MemoryRouter,
      null,
      createElement(Vitals, { row, chambers: [], current: true, bills: null, rollCalls: null }),
    ),
  );

describe("an open session's vitals", () => {
  it("say the session has not adjourned, with no days to sine die", () => {
    const html = vitals({
      convened: "2027-01-11",
      convened_source: "unverified",
      sine_die: null,
      sine_die_note: "The session has not adjourned; no sine die or general effective date yet.",
    });
    expect(html).toContain("<dt>Sine die</dt><dd>Not yet<small>the session has not adjourned</small></dd>");
    expect(html).not.toContain("Days to sine die");
  });
  it("leave the cell out where neither a date nor the note is held", () => {
    expect(vitals({ convened: "1912-03-18", sine_die: null })).not.toContain("Sine die");
  });
});
