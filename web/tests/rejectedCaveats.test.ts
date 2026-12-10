// A rejected measure's note drops the uncertain-date note only on the act's own page: on a section's history the
// uncertain note is about other acts' events and stays (builds from 2026-12-10).
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Caveats, ownActCaveats } from "../src/components/Envelope.tsx";

const rejected = {
  code: "referendum_rejected",
  text: "Proposition 202 was rejected by the voters at the 2000 General election: its changes never took effect.",
};
const uncertain = {
  code: "effective_uncertain",
  text: "Some events have no firm effective date; their clause text is included.",
};

describe("rejected measures and uncertain dates", () => {
  it("a section's history keeps both notes", () => {
    const html = renderToStaticMarkup(createElement(Caveats, { caveats: [uncertain, rejected] }));
    expect(html).toContain("Rejected by the voters");
    expect(html).toContain("Effective date uncertain");
  });
  it("an act's own page drops the uncertain date beside the rejection", () => {
    expect(ownActCaveats([uncertain, rejected])).toEqual([rejected]);
  });
  it("an act not rejected keeps its uncertain date", () => {
    expect(ownActCaveats([uncertain])).toEqual([uncertain]);
    expect(ownActCaveats(undefined)).toBeUndefined();
  });
});
