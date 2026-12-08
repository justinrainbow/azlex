import { describe, expect, it } from "vitest";
import { holdsFinding } from "../src/routes/Dashboard.tsx";

describe("the index status finding", () => {
  it("says what the build holds from its counts, leaving out what it does not count", () => {
    expect(
      holdsFinding(
        { sections: 39332, floor_votes: { votes: 28061 }, committee_votes: { votes: 22950 } },
        { count: 244, acts_indexed: 25856, year_from: 1912, year_to: 2026 },
        [1997, 2026, 2010],
      ),
    ).toBe(
      "It holds 39,332 statute sections from 3 compilations (1997–2026), 25,856 acts, resolutions and measures of 244 sessions (1912–2026), and 28,061 floor and 22,950 committee roll calls.",
    );
    expect(holdsFinding({ sections: 10 }, undefined, [])).toBe("It holds 10 statute sections.");
    expect(holdsFinding({}, undefined, [])).toBeNull();
  });
});
