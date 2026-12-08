import { describe, expect, it } from "vitest";
import { lookupPath, regularSessionSlug } from "../src/lookup.ts";
import { recordParts } from "../src/routes/Front.tsx";

describe("lookup", () => {
  it("opens a section, a bill with its year, or a search", () => {
    expect(lookupPath("A.R.S. § 28-2153")).toBe("/ars/28-2153");
    expect(lookupPath("HB 2001 2023")).toBe("/bills/56th-legislature-1st-regular-session/HB2001");
    expect(lookupPath("sb1070, 2010")).toBe("/bills/49th-legislature-2nd-regular-session/SB1070");
    expect(lookupPath("HB 2001")).toBe("/search?q=HB%202001");
    expect(lookupPath("groundwater")).toBe("/search?q=groundwater");
    expect(lookupPath("  ")).toBeNull();
  });

  it("names the regular session of a year", () => {
    expect(regularSessionSlug(1912)).toBe("1st-legislature-1st-regular-session");
    expect(regularSessionSlug(1913)).toBe("1st-legislature-2nd-regular-session");
    expect(regularSessionSlug(1915)).toBe("2nd-legislature-1st-regular-session");
    expect(regularSessionSlug(2024)).toBe("56th-legislature-2nd-regular-session");
    expect(regularSessionSlug(1900)).toBeNull();
  });
});

describe("the record's parts", () => {
  it("take their years from the coverage answer, and fall back when it has none", () => {
    const parts = recordParts({
      compilations: [
        { year: 1997, titles: 3 },
        { year: 2026, titles: 47 },
      ],
      sessions: { year_from: 1912, year_to: 2026, acts_indexed: 10, count: 2 },
      floor_votes: { years: { house: [[1947, 2025]], senate: [[1947, 2024]] } },
    });
    expect(parts.find((p) => p.name === "Statutes")?.years).toBe("1997–2026");
    expect(parts.find((p) => p.name === "Statutes")?.thin).toContain("part of 3 titles");
    expect(parts.find((p) => p.name === "Floor roll calls")?.years).toBe("1947–2025");
    expect(recordParts(undefined).find((p) => p.name === "Statutes")?.years).toBe("1997 on");
  });
});

it("names the spans' first years and missing years where coverage gives them", () => {
  const parts = recordParts({
    spans: {
      election_results_general: { from: 1974, to: 2026 },
      candidate_filings: { from: 1998, to: 2026, gaps: [2016] },
      ballot_measures: { from: 1914, to: 2026, gaps: [1916, 1918, 1966] },
      districts: { from: 2002, to: 2022, years: [2002, 2012, 2022] },
    },
  });
  const by = (n: string) => parts.find((p) => p.name === n)!;
  expect(by("Elections").years).toBe("1974–2026");
  expect(by("Elections").thin).toContain("No candidates' filings are held for 2016.");
  expect(by("Ballot measures").thin).toBe("None are held for the elections of 1916, 1918 and 1966.");
  expect(by("Districts").held).toContain("first used in 2002, 2012 and 2022");
  expect(by("Districts").years).toBe("2002 on");
});
