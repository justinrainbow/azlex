import { describe, expect, it } from "vitest";
import { regularSessionYear } from "../src/format.ts";
import {
  basis,
  billLabel,
  noteWords,
  sponsorOutcome,
  tally,
  type Vote,
  motionLabel,
  motionName,
  questionName,
} from "../src/components/Votes.tsx";

const vote = (v: Partial<Vote>) =>
  ({ yes: 25, no: 5, not_voting: null, excused: null, absent: null, vacant: null, ...v }) as Vote;

describe("floor votes", () => {
  it("prints a bill as the journals do", () => {
    expect(billLabel("SB1729")).toBe("SB 1729");
    expect(billLabel("HCR2001")).toBe("HCR 2001");
  });

  it("knows which sessions the journals reach", () => {
    expect(noteWords("undated: no row of the bill's status overview for this roll call")).toBe(
      "No date found: no row of the bill's status overview for this roll call.",
    );
    expect(
      noteWords("emergency: the act is an emergency measure; this journal prints no emergency mark beside its votes"),
    ).toBe(
      "Emergency clause: the act is an emergency measure; this journal prints no emergency mark beside its votes.",
    );
    expect(noteWords("one seat vacant from 1952-03-20, inferred from the totals")).toBe(
      "One seat vacant from Mar 20, 1952, inferred from the totals.",
    );
    expect(noteWords("yes count read 17, 18 named")).toBe(
      "The yes count reads 17 in the scan; the 18 names printed are counted instead.",
    );
    expect(noteWords("Senate Bill 1240 failed to pass.")).toBe("Senate Bill 1240 failed to pass.");
    expect(noteWords("measure read SB1687 in the heading; the journal names SB167 after the vote")).toBe(
      "The heading reads SB 1687, but the journal names SB 167 after the vote; it is listed under SB 167.",
    );
    expect(noteWords("the heading reads HB2001; the journal names HB201 after the vote")).toBe(
      "The heading reads HB 2001, but the journal names HB 201 after the vote; it is listed under HB 2001, as the heading reads.",
    );
    expect(basis({ outcome_basis: "counted: 28 ayes against the 16 a majority needs" } as Vote)).toMatch(
      /^Result worked out from the count: 28 ayes against the 16 a majority needs\. The bill status page prints/,
    );
    // a Committee of the Whole vote or motion to amend: ayes against nays, no chamber majority to reach
    expect(basis({ outcome_basis: "counted: 14 ayes against 14 nays" } as Vote)).toBe(
      "Result worked out from the count: 14 ayes against 14 nays; a vote in the Committee of the Whole carries with more ayes than nays. The bill status page prints the tally but no result.",
    );
    expect(motionName("cow motion to amend")).toBe("Committee of the whole, motion to amend");
    expect(motionName("committee of the whole")).toBe("Committee of the whole");
    // a procedural vote on a miscellaneous motion is named once
    const proc = { motion: "miscellaneous motion", question: "procedure" } as Vote;
    expect(motionLabel(proc)).toBe("Procedural motion");
    expect(questionName(proc)).toBeNull();
    expect(questionName({ motion: "third reading", question: "procedure" } as Vote)).toBe("on a procedural motion");
  });

  it("gives the tally in words, with the rest only when there are any", () => {
    expect(tally(vote({}))).toBe("25 yes, 5 no");
    expect(tally(vote({ yes: 43, no: 16, vacant: 1 }))).toBe("43 yes, 16 no, 1 vacant");
    expect(tally(vote({ yes: 40, no: null }))).toBe("40 yes, nays not printed");
  });

  it("says how a result is known", () => {
    expect(basis(vote({ outcome_basis: "stated" }))).toBe("Result as the journal states it.");
    expect(basis(vote({ outcome_basis: "count: a majority, short of the two-thirds for the emergency" }))).toBe(
      "Result worked out from the count: a majority, short of the two-thirds for the emergency.",
    );
    expect(basis(vote({ outcome_basis: "count" }))).toMatch(/may have failed with a majority/);
    expect(basis(vote({ outcome_basis: null }))).toBeNull();
  });
});

describe("regularSessionYear", () => {
  it("dates a regular session from its slug", () => {
    expect(regularSessionYear("1st-legislature-1st-regular-session")).toBe(1912);
    expect(regularSessionYear("48th-legislature-2nd-regular-session")).toBe(2008);
    expect(regularSessionYear("56th-legislature-1st-regular-session")).toBe(2023);
    expect(regularSessionYear("56th-legislature-1st-special-session")).toBeNull();
  });
});

describe("which sessions a bill's page has a record for", () => {
  it("gives roll calls from 1947 and sponsors from 1997", async () => {
    const { hasBillRecord, sponsorsHeld } = await import("../src/components/Votes.tsx");
    expect(hasBillRecord("18th-legislature-1st-regular-session")).toBe(true);
    expect(hasBillRecord("17th-legislature-2nd-regular-session")).toBe(false);
    expect(sponsorsHeld("37th-legislature-1st-regular-session")).toBe(false);
    expect(sponsorsHeld("43rd-legislature-1st-regular-session")).toBe(true);
  });
});

describe("the journal's history of bills", () => {
  it("says a tally was confirmed, or how the history's differs", async () => {
    const { historyDiffers, historyWords } = await import("../src/components/Votes.tsx");
    expect(historyWords("confirmed by the House journal's history of bills (p. 943)")).toBe(
      "Confirmed by the House journal's history of bills (p. 943).",
    );
    const differs = "the House journal's history of bills (p. 733) prints 77-2-1; the day page 0-2-1";
    expect(historyWords(differs)).toBe(
      "The House journal's history of bills (p. 733) prints 77 yes, 2 no, 1 not voting; the day page, 0 yes, 2 no, 1 not voting.",
    );
    expect(historyDiffers({ history_check: differs })).toBe(true);
    expect(historyDiffers({ history_check: "confirmed by the Senate journal's history of bills (p. 12)" })).toBe(false);
    expect(historyDiffers({ history_check: null })).toBe(false);
  });
});

describe("sponsorOutcome", () => {
  it("says a measure became law by its chapter or its act, else vetoed, else none found", () => {
    expect(sponsorOutcome({ chapter: 113, act_id: null, vetoed: false })).toBe("law");
    expect(sponsorOutcome({ chapter: undefined, act_id: 20134, vetoed: false })).toBe("law");
    expect(sponsorOutcome({ chapter: undefined, act_id: 1, vetoed: true })).toBe("law"); // a veto overridden
    expect(sponsorOutcome({ chapter: undefined, act_id: null, vetoed: true })).toBe("vetoed");
    expect(sponsorOutcome({ chapter: undefined, act_id: null, vetoed: false })).toBe("none");
  });
});

import { indexTitle, noteCut, noteParts, sponsorName, subjectQuery } from "../src/components/Votes.tsx";

describe("the Senate index's titles", () => {
  it("reads a sponsor's printed name as a person's", () => {
    expect(sponsorName("CREWS, Quantá")).toBe("Quantá Crews");
    expect(sponsorName("ABOUD, PAULA")).toBe("Paula Aboud");
    expect(sponsorName("McCUNE DAVIS, DEBBIE")).toBe("Debbie McCune Davis");
    expect(sponsorName("Griffin")).toBe("Griffin");
    expect(sponsorName("Proud,Terri")).toBe("Terri Proud");
    expect(sponsorName("Gowan, David M., Sr")).toBe("David M. Gowan, Sr");
    expect(sponsorName('Vogt,Janson T Ted"')).toBe("Janson T Ted Vogt");
    expect(sponsorName("Smith, John, Mary")).toBe("Smith, John, Mary");
  });
  it("takes a title apart from the index's note on related bills and a changed subject", () => {
    expect(indexTitle("income tax brackets; inflation index - Identical to SB 1088; See HB 2083")).toEqual({
      title: "income tax brackets; inflation index",
      now: null,
      note: "Identical to SB 1088; See HB 2083",
    });
    expect(
      indexTitle(
        "technical correction; unclaimed property; transition (now: fire sprinklers; permits; regulation)  - See HB 2005; SB's 1169, Ch 152, and 1335, Ch 88",
      ),
    ).toEqual({
      title: "technical correction; unclaimed property; transition",
      now: "fire sprinklers; permits; regulation",
      note: "See HB 2005; SB's 1169, Ch 152, and 1335, Ch 88",
    });
    expect(indexTitle(".Identical to SB 1314")).toEqual({ title: "", now: null, note: "Identical to SB 1314" });
    expect(indexTitle("marijuana; regulation; taxation.  - See HB 2477").title).toBe("marijuana; regulation; taxation");
    expect(indexTitle("day of racial healing; observed")).toEqual({
      title: "day of racial healing; observed",
      now: null,
      note: null,
    });
  });
  it("links each bill the note names, carries the prefix across a list, and says where the line is cut", () => {
    expect(noteParts("See HB's 2104 and 2679; SB's 1109, 1220 and 1477, Ch 16")).toEqual([
      "See ",
      { bill: "HB2104", label: "HB 2104" },
      " and ",
      { bill: "HB2679", label: "HB 2679" },
      "; ",
      { bill: "SB1109", label: "SB 1109" },
      ", ",
      { bill: "SB1220", label: "SB 1220" },
      " and ",
      { bill: "SB1477", label: "SB 1477" },
      ", ",
      { chapter: "16", label: "ch. 16" },
    ]);
    // a chapter after a bill is the act it became; the next bill keeps the list's prefix
    expect(noteParts("See HB 2444, Ch 72 and HB 2660")).toEqual([
      "See ",
      { bill: "HB2444", label: "HB 2444" },
      ", ",
      { chapter: "72", label: "ch. 72" },
      " and ",
      { bill: "HB2660", label: "HB 2660" },
    ]);
    expect(noteParts("Identical to SCM 1015")).toEqual(["Identical to ", { bill: "SCM1015", label: "SCM 1015" }]);
    // a line cut short: the dangling "and" goes, the bills named stand for the rest, and noteCut says so
    expect(noteParts("See HBs 2577 and")).toEqual(["See ", { bill: "HB2577", label: "HB 2577" }, " and others"]);
    expect(noteParts("See HB 2104, SB 1109,")).toEqual([
      "See ",
      { bill: "HB2104", label: "HB 2104" },
      ", ",
      { bill: "SB1109", label: "SB 1109" },
      " and others",
    ]);
    expect(noteParts("See HBs")).toEqual(["See HBs"]);
    expect(noteCut("See HBs 2577 and")).toBe(true);
    expect(noteCut("See HB 2319, Ch 108")).toBe(false);
    expect(noteParts("See HB 2319, Ch 108")).toEqual([
      "See ",
      { bill: "HB2319", label: "HB 2319" },
      ", ",
      { chapter: "108", label: "ch. 108" },
    ]);
  });
});

describe("subjectQuery", () => {
  it("takes a short title's first clause as the words to find other bills by", () => {
    expect(subjectQuery("vacation rentals; short-term rentals; restrictions")).toBe("vacation rentals");
    expect(subjectQuery("State board of optometry")).toBe("state board of optometry");
    expect(subjectQuery("Appropriations: general fund (2024)")).toBe("appropriations");
    expect(subjectQuery("day of racial healing; observed.")).toBe("day of racial healing");
  });
  it("gives nothing for a title with no words to search by, or too many", () => {
    expect(subjectQuery("2024")).toBeNull();
    expect(subjectQuery("")).toBeNull();
    expect(subjectQuery(null)).toBeNull();
    expect(subjectQuery("a b c d e f g h")).toBeNull();
    expect(subjectQuery("an act relating to the regulation of short-term rentals in cities")).toBeNull();
  });
});
