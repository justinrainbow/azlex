import { describe, expect, it } from "vitest";
import { byElection, keptOffWords, type Measure } from "../src/components/Measures.tsx";
import { measureOutcome } from "../src/routes/Documents.tsx";

const base: Measure = {
  session_slug: "1950",
  year: 1950,
  number: 310,
  election: "1950 General",
  yes: null,
  no: null,
  passed: null,
  description: null,
  votes_source: null,
};

describe("a measure kept off the ballot", () => {
  it("says why, at its election, in place of an unread result", () => {
    const m = { ...base, not_on_ballot: "insufficient signatures." };
    expect(keptOffWords(m)).toBe("Kept off the 1950 General election's ballot: insufficient signatures.");
    expect(measureOutcome(m)).toBe("Kept off the 1950 General election's ballot: insufficient signatures.");
    expect(keptOffWords({ not_on_ballot: "" })).toBe("Kept off the ballot.");
  });

  it("leaves the rest alone", () => {
    expect(keptOffWords(base)).toBeNull();
    expect(measureOutcome(base)).toBe("The result is not read at the 1950 General election.");
  });

  it("is not counted as a result not read", () => {
    const [row] = byElection([base, { ...base, number: 320, not_on_ballot: "withdrawn" }]);
    expect(row).toMatchObject({ measures: 2, unread: 2, keptOff: 1 });
  });
});
