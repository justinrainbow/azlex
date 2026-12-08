import { describe, expect, it } from "vitest";
import { isSpecial, measureHref, propositionMatches } from "../src/components/Measures.tsx";

describe("a special election's proposition", () => {
  const general = { election: "1950", year: 1951, number: 100 };
  const special = { election: "1950 Special", year: 1951, number: 100 };
  it("links a special election's measure by its election", () => {
    expect(isSpecial(special)).toBe(true);
    expect(isSpecial(general)).toBe(false);
    expect(measureHref(special)).toBe("/ballot-measures/1950/100?election=1950%20Special");
    expect(measureHref(general)).toBe("/ballot-measures/1950/100");
  });
  it("narrows to the named election, and holds the year's measures without one", () => {
    expect(propositionMatches([general, special], "1950", "1950 Special")).toEqual([special]);
    expect(propositionMatches([general, special], "1950", null)).toEqual([general, special]);
    // a name not held falls back to the year's measures
    expect(propositionMatches([general, special], "1950", "1950 Primary")).toEqual([general, special]);
  });
});
