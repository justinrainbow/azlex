import { describe, expect, it } from "vitest";
import { evidenceWords } from "../src/routes/People.tsx";
import { UNIT_WORDS, countWords } from "../src/routes/Section.tsx";

describe("where the Session Laws show an officeholder", () => {
  it("names the kinds of evidence in words, with the count of citations", () => {
    expect(
      evidenceWords({
        evidence: [{ source: "signature" }, { source: "signature" }, { source: "governor's message (heading)" }],
        evidence_count: 11,
      }),
    ).toBe("Acts signed and messages (11 citations)");
    expect(evidenceWords({ evidence: [{ source: "officials list" }], evidence_count: 1 })).toBe("The officials list");
    expect(evidenceWords({ evidence: [], evidence_count: 0 })).toBe("");
  });
});

describe("a section's citations", () => {
  it("counts the rows, and says 'the first' where the tool stopped at its limit", () => {
    expect(countWords(26, 100)).toBe("26");
    expect(countWords(100, 100)).toBe("the first 100");
    expect(countWords(1000, 1000)).toBe("the first 1,000");
  });
  it("words what an act's unit does with the section", () => {
    expect(UNIT_WORDS.amendment).toBe("amends it");
    expect(UNIT_WORDS.other).toBeUndefined();
  });
});
