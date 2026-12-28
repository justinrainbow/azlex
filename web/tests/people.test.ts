import { describe, expect, it } from "vitest";
import { evidenceWords } from "../src/routes/People.tsx";
import { UNIT_WORDS, countWords, mentionWords, unitWords } from "../src/routes/Section.tsx";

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
  it("takes the verb from the history where it holds the same unit (25-320.01)", () => {
    const events = [
      { act_id: 16547, act_section: "1", action: "add" },
      { act_id: 16801, act_section: "25", action: "repeal" },
    ];
    // "is amended by adding section 25-320.01" is an amending unit that adds the section
    expect(unitWords({ act_id: 16547, act_section: "1", unit_kind: "amendment" }, events)).toBe("adds it");
    // a delayed repeal's unit has no kind the table words
    expect(unitWords({ act_id: 16801, act_section: "25", unit_kind: "other" }, events)).toBe("repeals it");
    // another unit of the same act keeps its own kind
    expect(unitWords({ act_id: 16801, act_section: "6", unit_kind: "amendment" }, events)).toBe("amends it");
    expect(unitWords({ act_id: 1, act_section: "2", unit_kind: "other" }, [])).toBeUndefined();
  });
  it("says where a unit that does not change it mentions it, and no more", () => {
    expect(mentionWords("emergency")).toBe("in its emergency clause");
    expect(mentionWords("applicability")).toBe("in its applicability clause");
    // an amending unit that only cites the section does not amend it
    expect(mentionWords("amendment")).toBeUndefined();
    expect(mentionWords("repeal")).toBeUndefined();
  });
});
