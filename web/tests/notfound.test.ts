import { describe, expect, it } from "vitest";
import { sectionIn, yearGuesses } from "../src/routes/NotFound.tsx";

describe("sectionIn", () => {
  it("finds a statute number in a path that no page answers", () => {
    expect(sectionIn("/sections/28-2153")).toBe("28-2153");
    expect(sectionIn("/ARS%2036-2903.01")).toBe("36-2903.01");
    expect(sectionIn("/statute/1-101/")).toBe("1-101");
    expect(sectionIn("/sessions/2023-05")).toBeNull();
    expect(sectionIn("/nothing")).toBeNull();
  });
});

describe("yearGuesses", () => {
  it("offers the year's session laws, or its elections, for a path that names only a year", () => {
    expect(yearGuesses("/sessions/2024").map((g) => g.to)).toEqual(["/acts/2024", "/search?from=2024&to=2024"]);
    expect(yearGuesses("/ballot-measures/2010")[0]).toEqual({
      to: "/elections?year=2010",
      label: "The 2010 elections",
    });
    expect(yearGuesses("/elections/1998/")[0].to).toBe("/elections?year=1998");
    expect(yearGuesses("/sessions/56th-legislature-1st-regular-session")).toEqual([]);
    expect(yearGuesses("/nothing/2024")).toEqual([]);
  });
});
