import { describe, expect, it } from "vitest";
import { tableDates } from "../src/format.ts";
import { compareSections } from "../src/routes/Section.tsx";

describe("compareSections", () => {
  it("orders section numbers as the A.R.S. prints them", () => {
    const got = ["13-4517.01", "13-452", "13-4517", "13-45", "4-118", "13-4517.1"].toSorted(compareSections);
    expect(got).toEqual(["4-118", "13-45", "13-452", "13-4517", "13-4517.01", "13-4517.1"]);
  });
});

import { laterHref, laterLabel, laterRefs, laterWords, measureWords } from "../src/components/VoterProtected.tsx";

describe("a voter-protected section's later acts (Legislative Council's Proposition 105 table)", () => {
  it("finds each session law and measure in the column's text and keeps the words between", () => {
    const parts = laterRefs(
      "L09, 3SS, Ch. 12, sec. 29 (amended); L22 Ch. 171, sec. 1 (amended); 2018 Prop. 306, sec. 1 (amended)",
    );
    expect(parts).toEqual([
      { kind: "act", year: 2009, special: 3, chapter: "12", section: "29" },
      " (amended); ",
      { kind: "act", year: 2022, special: null, chapter: "171", section: "1" },
      " (amended); ",
      { kind: "measure", year: 2018, prop: "306", section: "1" },
      " (amended)",
    ]);
    expect(laterRefs("L98, Ch. 295, sec. 10, as amended by L03, Ch. 264, sec. 46 (repealed)")).toMatchObject([
      { year: 1998, chapter: "295" },
      ", as amended by ",
      { year: 2003, chapter: "264", section: "46" },
      " (repealed)",
    ]);
    expect(laterRefs("L12, Ch.170, sec. 2 (amended)")[0]).toMatchObject({ year: 2012, chapter: "170", section: "2" });
  });
  it("links a regular session's act by its year and a special session's by its slug", () => {
    expect(laterHref({ kind: "act", year: 2011, special: null, chapter: "336", section: "4" })).toBe("/acts/2011/336");
    expect(laterHref({ kind: "act", year: 2009, special: 3, chapter: "12", section: "29" })).toBe(
      "/acts/49th-legislature-3rd-special-session/12",
    );
    expect(laterHref({ kind: "act", year: 2010, special: 7, chapter: "12", section: "17" })).toBe(
      "/acts/49th-legislature-7th-special-session/12",
    );
    expect(laterHref({ kind: "measure", year: 2018, prop: "306", section: null })).toBe("/ballot-measures/2018/306");
  });
  it("names them in words", () => {
    expect(laterLabel({ kind: "act", year: 2011, special: null, chapter: "336", section: "4" })).toBe(
      "Laws 2011, chapter 336, § 4",
    );
    expect(laterLabel({ kind: "act", year: 2009, special: 3, chapter: "12", section: null })).toBe(
      "Laws 2009, third special session, chapter 12",
    );
    expect(laterLabel({ kind: "measure", year: 2018, prop: "306", section: "1" })).toBe("Proposition 306 (2018), § 1");
  });
  it("says what the voters did and what kind of measure it was", () => {
    expect(measureWords({ action: "Added", election: "2010", type: "I", prop: "203" })).toEqual({
      did: "added it",
      kind: ", an initiative",
    });
    expect(measureWords({ action: "T & R to", election: "1998", type: "R", prop: "201" })).toEqual({
      did: "transferred and renumbered it",
      kind: ", a referred measure",
    });
    expect(laterWords(null)).toBe("none");
    expect(laterWords("(amended)")).toBe("words");
    expect(laterWords("L11, Ch. 336, sec. 4 (amended)")).toBe("refs");
    expect(tableDates(" (repealed 1/1/33)")).toBe(" (repealed Jan 1, 2033)");
    expect(tableDates(" (repealed 12/31/1999)")).toBe(" (repealed Dec 31, 1999)");
  });
});

import { oneNoTextNote } from "../src/routes/Section.tsx";

describe("a section no compilation holds", () => {
  const brief = { code: "no_snapshot", text: "No compilation snapshot holds 41-729.01." };
  const fuller = {
    code: "no_snapshot",
    text: "No compiled text of 41-729.01 is held (compilations are captured from 1999 on).",
  };
  const scans = { code: "ocr_text", text: "Act events come from OCR'd session-law print." };
  it("is told so once, beside the text, in the history's fuller words", () => {
    expect(oneNoTextNote([brief], [scans, fuller])).toEqual({ text: [fuller], history: [scans] });
  });
  it("keeps both lists as they are until the history has come, or where the text is held", () => {
    expect(oneNoTextNote([brief], undefined)).toEqual({ text: [brief], history: [] });
    expect(oneNoTextNote([], [scans, fuller])).toEqual({ text: [], history: [scans, fuller] });
  });
});

describe("a note both tools give word for word", () => {
  it("is said once, beside the text (45-615.01's scheduled repeal)", () => {
    const repeal = { code: "scheduled_repeal", text: "45-615.01 is set to be repealed effective 2033-04-01." };
    const scans = { code: "ocr_text", text: "Act events come from OCR'd session-law print." };
    const { text, history } = oneNoTextNote([repeal], [scans, { ...repeal }]);
    expect(text).toEqual([repeal]);
    expect(history).toEqual([scans]);
  });
});
