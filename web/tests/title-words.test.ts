import { describe, expect, it } from "vitest";
import { titleWords } from "../src/routes/Search.tsx";
import { titleNameIn } from "../src/titleNames.ts";

describe("titleWords", () => {
  const runs = {
    "45": [{ from: 1997, name: "Waters" }],
    "36": [{ from: 1997, name: "Public Health and Safety" }],
    "8": [
      { from: 1997, name: "Children" },
      { from: 2013, name: "Child Safety" },
    ],
  };
  const names = (t: string, y?: number | string | null) => titleNameIn(runs, t, y);
  it("names a result's title from its section number, before the year", () => {
    expect(titleWords("45-189.01", names)).toBe("Title 45, Waters; ");
    expect(titleWords("36-2807", names)).toBe("Title 36, Public Health and Safety; ");
  });
  it("names the title as the hit's compilation year called it", () => {
    expect(titleWords("8-201", names, 2010)).toBe("Title 8, Children; ");
    expect(titleWords("8-201", names, 2024)).toBe("Title 8, Child Safety; ");
    expect(titleWords("8-201", names)).toBe("Title 8, Child Safety; ");
  });
  it("says nothing for a title without a name, or before the names have loaded", () => {
    expect(titleWords("99-101", names)).toBe("");
    expect(titleWords("45-189.01", () => null)).toBe("");
    expect(titleWords("Const. art. 4", names)).toBe("");
  });
});

describe("resultsWords", () => {
  it("says what a search found, in one sentence, with a list at its limit as at least", async () => {
    const { resultsWords } = await import("../src/routes/Search.tsx");
    expect(resultsWords({ sections: 50, acts: 12, messages: 0, bills: 25 }, "water", 50)).toBe(
      "Found at least 50 statutes, 12 session laws and 25 bills for “water”.",
    );
    expect(resultsWords({ sections: 0, acts: 0, messages: 1, bills: 50 }, "water", 50, 382)).toBe(
      "Found 382 bills and 1 governor's message for “water”.",
    );
    expect(resultsWords({ sections: 0, acts: 0, messages: 0, bills: 0 }, "zzzq", 50)).toBe("Nothing found for “zzzq”.");
    expect(resultsWords({ sections: 1, acts: 0, messages: 0, bills: 0 }, "x", 50)).toBe("Found 1 statute for “x”.");
  });
});

describe("bills in search", () => {
  it("sets the Senate index's cross-references apart from the title", async () => {
    const { billTitle, relatedBills } = await import("../src/routes/Search.tsx");
    const t = "income tax brackets; inflation index - Identical to SB 1088; See HB 2083";
    expect(billTitle(t)).toBe("income tax brackets; inflation index");
    expect(relatedBills(t)).toBe("Identical to SB 1088; See HB 2083");
    expect(billTitle("political signs; removal  - See HB 2644; SB's 1042 and 1376")).toBe("political signs; removal");
    expect(relatedBills("water supply development; definition; snowpack")).toBeNull();
    // a dash inside the title is not a cross-reference
    expect(billTitle("K-12 funding - formula")).toBe("K-12 funding - formula");
  });
  it("labels a bill, says what became of it, and counts newest-first lists", async () => {
    const { becameWords, billCountWords, searchedWords } = await import("../src/routes/Search.tsx");
    const { billLabel } = await import("../src/components/Votes.tsx");
    expect(billLabel("HB2429")).toBe("HB 2429");
    expect(billLabel("SCR1001")).toBe("SCR 1001");
    const { billTitle } = await import("../src/routes/Search.tsx");
    expect(billTitle("vacation rentals;")).toBe("vacation rentals");
    expect(billTitle(" vacation rentals; short-term rentals; occupancy ")).toBe(
      "vacation rentals; short-term rentals; occupancy",
    );
    expect(billTitle(null)).toBe("");
    expect(becameWords({ chapter: "343", year: 2022, signed_date: "2022-07-06" })).toBe(
      "became Laws 2022, ch. 343, signed Jul 6, 2022",
    );
    expect(becameWords({ chapter: null, year: 2026 })).toBe("no act of that session is held for it");
    expect(becameWords({ chapter: null, year: 2023, vetoed: true, veto_date: "April 3 2023" })).toBe(
      "vetoed April 3, 2023",
    );
    expect(becameWords({ chapter: null, year: 1999, vetoed: true, veto_date: null })).toBe("vetoed");
    expect(billCountWords(50, 50)).toBe("the 50 newest matches");
    expect(billCountWords(25, 50)).toBe("25");
    expect(billCountWords(50, 50, 312)).toBe("the 50 newest of 312");
    expect(billCountWords(100, 50, 1312)).toBe("the 100 newest of 1,312");
    expect(billCountWords(40, 50, 40)).toBe("40");
    expect(billCountWords(50, 50, 50)).toBe("50");
    expect(
      searchedWords(
        "bills' short titles, passed or not: the versions azleg.gov posted (1997 on, as Wayback holds them), the staff's fact sheets (1997-2006) and the sponsor lists (2007 on); every term must appear in the title; newest first; `offset` pages",
      ),
    ).toBe(
      "Searched: bills' short titles, passed or not, from the versions azleg.gov posted (1997 on, as the Wayback Machine holds them), the staff's fact sheets (1997-2006) and the sponsor lists (2007 on); every word must be in the title; newest first. From and To narrow it by the session's year.",
    );
    const { foundWords } = await import("../src/routes/Search.tsx");
    expect(foundWords("version")).toBe("");
    expect(foundWords("version,sponsor list")).toBe("");
    expect(foundWords("sponsor list")).toBe(" (title from the sponsor list)");
    expect(foundWords("fact sheet,sponsor list")).toBe(" (title from the staff's fact sheet and the sponsor list)");
    expect(foundWords(null)).toBe("");
  });
});
