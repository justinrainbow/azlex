import { describe, expect, it } from "vitest";
import {
  actNoteWords,
  byStage,
  hasFiscalNotes,
  impactLine,
  latestNote,
  noteParts,
  noteTitle,
  notesByBill,
  noteWords,
  stageWords,
  sessionNoteWords,
} from "../src/components/FiscalNotes.tsx";

const NOTE =
  "Fiscal Note   BILL # SB 1371 TITLE: income tax; subtraction; retirement distribution SPONSOR: Mesnard STATUS: As Introduced PREPARED BY: Benjamin Newcomb   Description  SB 1371 would subtract distributions from pension accounts from the calculation of Arizona gross income. The bill would become effective retroactively from Tax Year 2025.  Estimated Impact  We estimate the bill would reduce General Fund revenue by $(913.5) million in FY 2026. The estimate is uncertain.  Local Government Impact  None";

describe("a fiscal note's text", () => {
  it("drops the header, reads the headings and keeps the paragraphs", () => {
    expect(noteParts(NOTE)).toEqual([
      { kind: "heading", text: "Description" },
      {
        kind: "body",
        text: "SB 1371 would subtract distributions from pension accounts from the calculation of Arizona gross income. The bill would become effective retroactively from Tax Year 2025.",
      },
      { kind: "heading", text: "Estimated Impact" },
      {
        kind: "body",
        text: "We estimate the bill would reduce General Fund revenue by $(913.5) million in FY 2026. The estimate is uncertain.",
      },
      { kind: "heading", text: "Local Government Impact" },
      { kind: "body", text: "None" },
    ]);
    // a 2006 note's title line is followed by the first section's heading: both are headings
    expect(noteParts("FISCAL ANALYSIS  Description  The bill does a thing.  Estimated Impact  None")).toEqual([
      { kind: "heading", text: "FISCAL ANALYSIS" },
      { kind: "heading", text: "Description" },
      { kind: "body", text: "The bill does a thing." },
      { kind: "heading", text: "Estimated Impact" },
      { kind: "body", text: "None" },
    ]);
    // a note read from a PDF's words is one single-spaced run: the header is cut at the first section, and the
    // section names open the parts
    expect(
      noteParts(
        "BILL # SB 1243 TITLE: appropriations; highway patrol SPONSOR: Aguirre STATUS: As Introduced REQUESTED BY: Senate PREPARED BY: Tony Vidale FISCAL YEAR 2001 2002 EXPENDITURES Highway User Revenue Fund $-0- $10,914,900 FISCAL ANALYSIS Description This bill provides appropriations to the Department. Estimated Impact The bill costs $10.9 million in FY 2002. Analysis The analysis follows.",
      ),
    ).toEqual([
      { kind: "body", text: "FISCAL YEAR 2001 2002 EXPENDITURES Highway User Revenue Fund $-0- $10,914,900" },
      { kind: "heading", text: "FISCAL ANALYSIS" },
      { kind: "heading", text: "Description" },
      { kind: "body", text: "This bill provides appropriations to the Department." },
      { kind: "heading", text: "Estimated Impact" },
      { kind: "body", text: "The bill costs $10.9 million in FY 2002." },
      { kind: "heading", text: "Analysis" },
      { kind: "body", text: "The analysis follows." },
    ]);
    expect(
      noteParts(
        "Fiscal Note BILL # SB 1217 TITLE: charitable tax credit SPONSOR: Yarbrough STATUS: As Introduced PREPARED BY:B Ben Beu tler Description The bill allows a donation. Estimated Impact We estimate a cost.",
      ),
    ).toEqual([
      { kind: "heading", text: "Description" },
      { kind: "body", text: "The bill allows a donation." },
      { kind: "heading", text: "Estimated Impact" },
      { kind: "body", text: "We estimate a cost." },
    ]);
    // a 2007 header prints "BILL  # HB 2466", two spaces before the #: still the header
    expect(
      noteParts(
        "BILL  # HB 2466 vehicle title BILL TITLE: SPONSOR: Pearce STATUS: As Amended  Description  The bill does a thing.",
      ),
    ).toEqual([
      { kind: "heading", text: "Description" },
      { kind: "body", text: "The bill does a thing." },
    ]);
    // another 2007 header lost the word BILL: "# HB 2466 … BILL TITLE: SPONSOR: …"
    expect(
      noteParts(
        "# HB 2466 vehicle title; registration BILL TITLE: SPONSOR: Pearce STATUS: As Amended PREPARED BY: Jake Corey FISCAL ANALYSIS Description As amended, the bill would do a thing.",
      ),
    ).toEqual([
      { kind: "heading", text: "FISCAL ANALYSIS" },
      { kind: "heading", text: "Description" },
      { kind: "body", text: "As amended, the bill would do a thing." },
    ]);
    // the 2021 header starts "JLBC BILL #"; it goes with the rest of the header
    expect(
      noteParts(
        "JLBC BILL # SB 1118 TITLE: heritage fund STATUS: Senate Engrossed  Description  The bill does a thing.",
      ),
    ).toEqual([
      { kind: "heading", text: "Description" },
      { kind: "body", text: "The bill does a thing." },
    ]);
  });
  it("gives the estimate's first sentence for the summary line, cut where long", () => {
    expect(impactLine(NOTE)).toBe(
      "We estimate the bill would reduce General Fund revenue by $(913.5) million in FY 2026.",
    );
    expect(impactLine("Fiscal Note  BILL # HB 1  Estimated Impact  " + "Word ".repeat(80).trim() + ". Next.")).toMatch(
      /…$/,
    );
    // a 2000 note is a table run together, with no "Estimated Impact" heading: no summary line
    expect(impactLine("Local Government FY 2000 FY 2001 School Districts $-0- $-0- $506,500 Cities $-0-")).toBeNull();
    expect(impactLine(null)).toBeNull();
  });
  it("says the stage, a revision and who asked and wrote", () => {
    expect(
      noteWords({ status: "As Introduced", revised: false, requested_by: null, prepared_by: "Benjamin Newcomb" }),
    ).toBe("As introduced; prepared by Benjamin Newcomb");
    expect(
      noteWords({
        status: "As Amended by Senate FIN",
        revised: true,
        requested_by: "Senate",
        prepared_by: "Hans Olofsson",
      }),
    ).toBe("As amended by Senate Finance, revised; asked for by the Senate, prepared by Hans Olofsson");
    expect(noteWords({ status: null, revised: false, requested_by: null, prepared_by: null })).toBe("The bill");
  });
  it("gives the act page one line: the newest note's stage and estimate, and where the rest are", () => {
    expect(
      actNoteWords([
        { status: "As Amended by House APPROP", revised: false, text: NOTE },
        { status: "As Introduced", revised: false, text: NOTE },
      ]),
    ).toBe(
      "JLBC's fiscal note on the bill as amended by House Appropriations estimated: “We estimate the bill would reduce General Fund revenue by $(913.5) million in FY 2026.” The bill's page holds all 2 notes.",
    );
    expect(actNoteWords([{ status: "As Introduced", revised: true, text: "Local Government FY 2000 $-0-" }])).toBe(
      "JLBC wrote a fiscal note on the bill as introduced; it is on the bill's page.",
    );
    expect(actNoteWords([])).toBeNull();
  });

  it("opens the session tab with the notes, the bills and how many became acts", () => {
    expect(sessionNoteWords(125, 118, 31)).toBe(
      "JLBC wrote 125 fiscal notes on 118 bills this session; 31 became acts.",
    );
    expect(sessionNoteWords(1, 1, 1)).toBe("JLBC wrote 1 fiscal note on one bill this session; it became an act.");
    expect(sessionNoteWords(3, 2, 2)).toBe(
      "JLBC wrote 3 fiscal notes on 2 bills this session; all of them became acts.",
    );
    expect(sessionNoteWords(2, 2, 0)).toBe(
      "JLBC wrote 2 fiscal notes on 2 bills this session; none of those bills became an act.",
    );
    expect(sessionNoteWords(4, 3, 1)).toBe("JLBC wrote 4 fiscal notes on 3 bills this session; 1 became an act.");
  });

  it("reads a note's title with its struck old subject set aside", () => {
    expect(
      noteTitle("~~ luxury tax; exemption; technical correction ~~ NOW: taxes; corporate reduction; family credit"),
    ).toEqual({
      title: "taxes; corporate reduction; family credit",
      was: "luxury tax; exemption; technical correction",
    });
    expect(noteTitle("technical correction; heritage fund; audit NOW: STO; scholarships; increase")).toEqual({
      title: "STO; scholarships; increase",
      was: "technical correction; heritage fund; audit",
    });
    expect(
      noteTitle(
        "~~ eminent domain NOW: income tax refund~~ NOW: House Appropriations Committee strike-everything amendment",
      ),
    ).toEqual({
      title: "House Appropriations Committee strike-everything amendment",
      was: "eminent domain",
    });
    expect(noteTitle("charitable tax credit; inflation indexing")).toEqual({
      title: "charitable tax credit; inflation indexing",
      was: null,
    });
    expect(noteTitle(null)).toEqual({ title: "", was: null });
  });

  it("takes the note at the bill's latest stage that has an estimate, whatever the file order", () => {
    const intro = { status: "As Introduced", text: NOTE };
    const amended = { status: "As Amended by House APPROP", text: NOTE };
    const engrossed = { status: "House Engrossed", text: NOTE };
    const noEstimate = { status: "Senate Engrossed", text: "Local Government FY 2000 $-0-" };
    expect(latestNote([intro, engrossed, amended])).toBe(engrossed);
    expect(latestNote([engrossed, noEstimate])).toBe(engrossed);
    expect(latestNote([intro, { status: "As Introduced", text: NOTE }])?.status).toBe("As Introduced");
    expect(latestNote([noEstimate])).toBeNull();
  });

  it("groups a session's notes by bill, bills in number order, each bill's notes in the tool's order", () => {
    const rows = [
      { bill: "SB1010", id: 1 },
      { bill: "HB2001", id: 2 },
      { bill: "SB1010", id: 3 },
      { bill: "HB2010", id: 4 },
    ];
    expect(notesByBill(rows).map(([b, ns]) => [b, ns.map((n) => n.id)])).toEqual([
      ["HB2001", [2]],
      ["HB2010", [4]],
      ["SB1010", [1, 3]],
    ]);
    expect(notesByBill([])).toEqual([]);
  });

  it("lists a bill's notes in the order of its stages, the file order kept within a stage", () => {
    const rows = [
      { status: "House Engrossed", id: 1 },
      { status: "As Introduced", id: 2 },
      { status: "As Amended by House APPROP", id: 3 },
      { status: "As Introduced", id: 4 },
      { status: "As Passed the Senate", id: 5 },
    ];
    expect(byStage(rows).map((r) => r.id)).toEqual([2, 4, 3, 1, 5]);
  });

  it("is held from the 44th Legislature on", () => {
    expect(hasFiscalNotes("43rd-legislature-2nd-regular-session")).toBe(false);
    expect(hasFiscalNotes("44th-legislature-1st-regular-session")).toBe(true);
    expect(hasFiscalNotes("57th-legislature-1st-regular-session")).toBe(true);
  });
});

describe("stageWords", () => {
  it("names the committee a code stands for, in the chamber and year of the note", () => {
    expect(stageWords("As Amended by Senate APPROP", 2024)).toBe("As amended by Senate Appropriations");
    expect(stageWords("As Amended by House WM", 2015)).toBe("As amended by House Ways and Means");
    expect(stageWords("As Amended by House TI", 2013)).toBe("As amended by House Technology and Infrastructure");
    expect(stageWords("As Amended by Senate COW", 2020)).toBe(
      "As amended by Senate the Committee of the Whole".replace("Senate the", "Senate the"),
    );
    expect(stageWords("As Amended by Senate HEALTH", 2010)).toBe("As amended by Senate Health");
    expect(stageWords("As Amended by Senate Finance", 2010)).toBe("As amended by Senate Finance");
    expect(stageWords("As Amended by Senate PS", 2010)).toBe("As amended by Senate PS");
    expect(stageWords("As Amended by Senate PSHS and Senate RULES", 2010)).toBe(
      "As amended by Senate PSHS and Senate Rules",
    );
    expect(stageWords("As Amended by House APPROP and Senate FIN", 2008)).toBe(
      "As amended by House Appropriations and Senate Finance",
    );
  });
  it("drops a staff name run onto the stage, and says nothing for a header with no stage", () => {
    expect(stageWords("As Introduced Senate Tony Vidale", 2023)).toBe("As introduced");
    expect(stageWords("House Engrossed", 2023)).toBe("House Engrossed");
    expect(stageWords("REQUESTED BY: Senate", 2001)).toBeNull();
    expect(stageWords(null)).toBeNull();
  });
});
