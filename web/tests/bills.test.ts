import { describe, expect, it } from "vitest";
import { billMatches } from "../src/components/Bills.tsx";
import { readerText } from "../src/caveats.ts";

const hb = { bill: "HB2001", title: "day of racial healing; observed", prime_sponsor: { name: "Crews" } };

describe("billMatches", () => {
  it("finds a bill by its number however typed", () => {
    expect(billMatches(hb, "HB 2001")).toBe(true);
    expect(billMatches(hb, "hb2001")).toBe(true);
    expect(billMatches(hb, "2001")).toBe(true);
    expect(billMatches(hb, "SB 2001")).toBe(false);
  });
  it("finds a bill by its title or its sponsor", () => {
    expect(billMatches(hb, "racial")).toBe(true);
    expect(billMatches(hb, "crews")).toBe(true);
    expect(billMatches(hb, "budget")).toBe(false);
    expect(billMatches(hb, "  ")).toBe(true);
  });
});

describe("get_bills caveats", () => {
  it("say what the list leaves out in the page's words", () => {
    const out = readerText(
      "captured_only",
      "A measure is listed when a source the index holds names it (sponsor lists, Wayback captures of bill versions, acts, veto letters, floor votes, fiscal notes): a bill no source names is missing. An outcome of none means only that no act or whole veto is known.",
    );
    expect(out).toContain("“None known”");
    expect(readerText("truncated", "500 of 1798 listed from offset 0; page with offset.")).toBe(
      "500 of the 1798 measures are listed here.",
    );
  });
});
