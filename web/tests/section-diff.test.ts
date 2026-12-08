import { describe, expect, it } from "vitest";
import { diffCounts, diffWords, diffVitals } from "../src/routes/SectionDiff.tsx";

const DIFF = `--- 36-2801 (2015, v1, wayback 20151007055550)
+++ 36-2801 (2024, v1, wayback 20250122065226)
@@ -3,4 +3,4 @@
 In this chapter, unless the context otherwise requires:
-1. "Allowable amount of marijuana"
-(a) With respect to a qualifying patient, the "allowable amount of marijuana" means:
+1. "Allowable amount of marijuana":
+(a) With respect to a qualifying patient, means:
+(b) A new paragraph.
 3. "Debilitating medical condition" means one or more of the following:`;

describe("a comparison's summary", () => {
  it("counts the paragraphs removed, added and kept, leaving the file and hunk lines out", () => {
    expect(diffCounts(DIFF)).toEqual({ removed: 2, added: 3, kept: 2 });
  });
  it("says it in a sentence, with the years and the reworded-paragraph note", () => {
    expect(diffWords(DIFF, "2015", "2024")).toBe(
      "Between the 2015 and 2024 texts, 2 paragraphs were removed and 3 added; 2 unchanged ones are shown around them. A paragraph reworded counts once on each side.",
    );
    expect(diffWords("@@ -1 +1 @@\n+Only an addition.", "2010", "2012")).toBe(
      "Between the 2010 and 2012 texts, 1 paragraph was added. A paragraph reworded counts once on each side.",
    );
  });
  it("does not call it one section's change across a renumbering", () => {
    expect(diffWords(DIFF, "2002", "2003", false, true)).toBe(
      "The texts under this number in 2002 and 2003 may be two different sections: between them, 2 paragraphs were removed and 3 added; 2 unchanged ones are shown around them. A paragraph reworded counts once on each side.",
    );
  });
});

describe("a cut comparison", () => {
  it("says its counts are of the part shown", () => {
    expect(diffWords("@@ -1 +1 @@\n+Only an addition.", "2010", "2012", true)).toMatch(
      /These are the counts of the part shown; the comparison is cut, and more changed after it\.$/,
    );
  });
});

describe("the comparison's opening", () => {
  it("counts paragraphs removed, added and shown, and the compilations holding it", () => {
    const diff = ["--- a", "+++ b", "@@ -1 +1 @@", " kept", "-old", "+new", "+more"].join("\n");
    expect(diffVitals({ diff }, [2025, 2003, 2010]).map((v) => [v.label, v.value, v.note])).toEqual([
      ["Removed", "1", "paragraph"],
      ["Added", "2", "paragraphs"],
      ["Unchanged shown", "1", "around the changes"],
      ["Compilations", "3", "hold it, 2003–2025"],
    ]);
    expect(diffVitals({ identical: true }, [])[0]).toMatchObject({ value: "0" });
  });
});
