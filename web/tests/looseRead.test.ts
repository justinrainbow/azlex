import { describe, expect, it } from "vitest";
import { readNoteWords } from "../src/components/Elections.tsx";
import { readerText } from "../src/caveats.ts";

describe("a row settled by a looser check", () => {
  it("reads its note as a sentence, with what stands", () => {
    expect(
      readNoteWords(
        "settled by a looser check than two readings laid out alike: one reading's counties sum to its total; a figure may be under the wrong county",
      ),
    ).toBe(
      "Settled by a looser check than two readings laid out alike: one reading's counties sum to its total; a figure may be under the wrong county. The total is borne out by two readings and stands.",
    );
  });
  it("points the caveat at the county table, in the old wording and the new", () => {
    const t = readerText(
      "ocr_text",
      "3 of these candidates' rows were settled from a scanned canvass by a looser check than two readings laid out alike (each such row's read note says which): 3 are readings whose counties sum to their totals. Check the canvass scan before quoting a county's figure.",
    );
    expect(t).toContain("(where a race spans counties, each such candidate is marked in its votes by county): 3 are");
    expect(t).not.toContain("read note");
    const fresh = t.replace(
      "where a race spans counties, each such candidate is marked in its votes by county",
      "a note on each such row says which",
    );
    expect(readerText("ocr_text", fresh)).toBe(t);
  });
});
