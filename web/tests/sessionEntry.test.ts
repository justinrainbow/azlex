// The almanac opening of a session's page: its sentence says only what the index holds.
import { describe, expect, it } from "vitest";
import { sessionDays, sessionFinding } from "../src/components/SessionEntry.tsx";
import { notesLine } from "../src/components/Entry.tsx";

describe("a session's finding", () => {
  it("2023: both chambers' majorities and what became of the measures held", () => {
    expect(
      sessionFinding({
        senate: "R",
        house: "R",
        current: false,
        bills: { total: 1676, enacted: 205, vetoed: 143, filed: 39, none: 1289 },
      }),
    ).toBe("Republicans held both chambers; 205 bills became law and 143 were vetoed.");
  });

  it("names no party for a chamber whose majority the roster cannot tell", () => {
    expect(
      sessionFinding({
        senate: "R",
        house: null,
        current: false,
        bills: { total: 10, enacted: 4, vetoed: 0, filed: 0, none: 6 },
      }),
    ).toBe("Republicans held the Senate; 4 bills became law.");
  });

  it("before the bill records, gives no total: the index knows those measures only by what became of them", () => {
    expect(
      sessionFinding({
        senate: "R",
        house: "D",
        current: false,
        bills: { total: 445, enacted: 423, vetoed: 7, filed: 15, none: 0 },
      }),
    ).toBe("Republicans held the Senate and Democrats the House; 423 bills became law and 7 were vetoed.");
  });

  it("a one-day special session with one act and no roster", () => {
    expect(
      sessionFinding({
        senate: null,
        house: null,
        current: false,
        bills: { total: 1, enacted: 1, vetoed: 0, filed: 0, none: 0 },
      }),
    ).toBe("1 bill became law.");
    expect(sessionFinding({ senate: null, house: null, current: true, bills: null })).toBeNull();
    expect(sessionDays("1990-11-13", "1990-11-13")).toBe(0);
  });

  it("speaks of a sitting legislature in the present, and counts the days between its dates", () => {
    expect(sessionFinding({ senate: "R", house: "R", current: true, bills: null })).toBe(
      "Republicans hold both chambers.",
    );
    expect(sessionDays("2023-01-09", "2023-07-31")).toBe(203);
    expect(sessionDays("2023-01-09", null)).toBeNull();
  });
});

describe("notesLine", () => {
  it("counts the folded notes", () => {
    expect(notesLine(1)).toBe("1 note on this page");
    expect(notesLine(3)).toBe("3 notes on this page");
  });
});
