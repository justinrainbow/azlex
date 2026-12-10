import { describe, expect, it } from "vitest";
import { pointLabel, sectionFinding } from "../src/routes/Section.tsx";

const ev = (year: number, chapter: string, action: string) => ({ year, chapter, action });

describe("a section's finding", () => {
  it("13-4517: added, amended by four acts (one twice in its rows), named for repeal, held in eight", () => {
    const events = [
      ev(1995, "250", "add"),
      ev(2017, "59", "amend"),
      ev(2022, "158", "amend"),
      ev(2022, "352", "amend"),
      ev(2023, "130", "amend"),
      ev(2023, "130", "repeal"),
    ];
    expect(sectionFinding(events, [1999, 2002, 2005, 2010, 2015, 2020, 2024, 2026])).toBe(
      "Added by Laws 1995, ch. 250 and amended by 4 acts since, the last Laws 2023, ch. 130, which also names it for repeal; its text is held in 8 compilations, 1999 to 2026.",
    );
  });

  it("one amendment and one compilation, or nothing held", () => {
    expect(sectionFinding([ev(2001, "12", "amend")], [2026])).toBe(
      "Amended by Laws 2001, ch. 12; its text is held in the 2026 compilation.",
    );
    expect(sectionFinding([], [])).toBeNull();
  });
});

describe("sectionFinding, a repeal of one version", () => {
  it("does not name it for repeal", () => {
    const events = [
      { year: 1990, chapter: "10", action: "add" },
      {
        year: 1995,
        chapter: "20",
        action: "repeal",
        version_only: { version: "as amended by Laws 1992, ch. 5", section_continued: "text" },
      },
    ];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1990, ch. 10.");
  });
});

describe("pointLabel", () => {
  it("names a special session, so two acts of one year are told apart", () => {
    const base = { year: 1997, act_id: 1 };
    expect(
      pointLabel({ ...base, session_slug: "43rd-legislature-2nd-special-session", chapter: "4", act_section: "44" }),
    ).toBe("Laws 1997, 2nd Special Session, ch. 4, § 44");
    expect(
      pointLabel({ ...base, session_slug: "43rd-legislature-1st-regular-session", chapter: "220", act_section: "59" }),
    ).toBe("Laws 1997, ch. 220, § 59");
  });
});

describe("sectionFinding, a number repealed and added again", () => {
  it("15-1061: tells of the section added again, not the one repealed with its title", () => {
    const events = [ev(1960, "48", "add"), ev(1981, "1", "repeal"), ev(1997, "4", "add"), ev(1997, "266", "amend")];
    expect(sectionFinding(events, [1997, 2026])).toBe(
      "Added by Laws 1997, ch. 4 and amended by Laws 1997, ch. 266; its text is held in 2 compilations, 1997 to 2026.",
    );
  });
  it("keeps a repeal set by the act that added it", () => {
    expect(sectionFinding([ev(2006, "358", "add"), ev(2006, "358", "repeal")], [])).toBe(
      "Added by Laws 2006, ch. 358, which also names it for repeal.",
    );
  });
});

const e = (year: number, chapter: string, action: string, effective: string) => ({ year, chapter, action, effective });

describe("sectionFinding, an act that repeals and adds a section on one day", () => {
  it("15-802: Laws 1993, ch. 83 repealed and enacted it anew, so it does not name it for repeal", () => {
    const events = [
      e(1982, "221", "amend", "1982-07-24"),
      e(1993, "83", "repeal", "1993-07-17"),
      e(1993, "83", "add", "1993-07-17"),
      e(2014, "244", "amend", "2014-07-24"),
    ];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1993, ch. 83 and amended by Laws 2014, ch. 244.");
    // a repeal the adding act sets for a later day stays
    expect(sectionFinding([e(2006, "358", "add", "2006-09-21"), e(2006, "358", "repeal", "2011-07-01")], [])).toBe(
      "Added by Laws 2006, ch. 358, which also names it for repeal.",
    );
  });
});

describe("a section renumbered away", () => {
  it("1-261: ends on the renumbering, naming the new number", () => {
    const events = [
      ev(1991, "1", "amend"),
      ev(2000, "249", "amend"),
      ev(2003, "233", "amend"),
      { ...ev(2008, "273", "renumber"), new_number: "19-113" },
    ];
    expect(sectionFinding(events, [1997, 1998, 1999, 2000, 2001, 2002, 2003, 2004])).toBe(
      "Amended by 3 acts, the last Laws 2003, ch. 233; Laws 2008, ch. 273 renumbers it as 19-113; its text is held in 8 compilations, 1997 to 2004.",
    );
  });
  it("10-1003: the act that renumbers the old section away adds the one held now", () => {
    const events = [
      { ...ev(1979, "65", "add"), effective: "1979-06-01" },
      { ...ev(1994, "223", "add"), effective: "1994-07-17" },
      { ...ev(1994, "223", "renumber"), effective: "1994-07-17", new_number: "10-2302" },
    ];
    expect(sectionFinding(events, [1998, 2026])).toBe(
      "Added by Laws 1994, ch. 223; its text is held in 2 compilations, 1998 to 2026.",
    );
  });
  it("a renumbering of one version does not end it", () => {
    const events = [
      ev(1990, "5", "add"),
      { ...ev(1995, "9", "renumber"), version_only: { version: "x" }, new_number: "1-2" },
    ];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1990, ch. 5.");
  });
});

describe("a repeal cancelled before its date", () => {
  it("does not end the section (49-373: a 1989 repeal from 2000, cancelled in 1991)", () => {
    const f = sectionFinding(
      [
        { year: 1986, chapter: "336", action: "add" },
        {
          year: 1989,
          chapter: "16",
          action: "repeal",
          effective: "2000-07-01",
          never_took_effect: { by: "Laws 1991, ch. 1" },
        },
      ],
      [1997, 1998],
    );
    expect(f).not.toContain("repeal");
  });
});

describe("amendments before the add", () => {
  it("are of the number's earlier text, not 'since' (3-101)", () => {
    const f = sectionFinding(
      [
        ev(1962, "98", "amend"),
        ev(1977, "167", "amend"),
        ev(1986, "368", "amend"),
        ev(1989, "162", "add"),
        ev(1995, "10", "amend"),
      ],
      [1997],
    );
    expect(f).toBe(
      "Added by Laws 1989, ch. 162 (3 acts amended the number's earlier text, the last Laws 1986, ch. 368) and amended by Laws 1995, ch. 10; its text is held in the 1997 compilation.",
    );
  });
});

describe("a reviewer's note", () => {
  it("is not quoted as the act's words, and loses its row number", async () => {
    const { reviewerClause, withoutReviewRow } = await import("../src/components/Text.tsx");
    expect(reviewerClause("from and after 2001-12-31 (review row 1370)")).toBe(true);
    expect(reviewerClause("This act is effective from and after December 31, 1996.")).toBe(false);
    expect(
      withoutReviewRow(
        "repealed with Title 3 (where the 1997 compilation places 3-101): read by machines; review row 1370",
      ),
    ).toBe("repealed with Title 3 (where the 1997 compilation places 3-101): read by machines");
  });
});

describe("an amendment in the add's own year", () => {
  it("counts as since only when it comes after the add in the record's order", () => {
    const f = sectionFinding([ev(1989, "100", "amend"), ev(1989, "162", "add"), ev(1989, "200", "amend")], []);
    expect(f).toBe(
      "Added by Laws 1989, ch. 162 (Laws 1989, ch. 100 amended the number's earlier text) and amended by Laws 1989, ch. 200.",
    );
  });
});

describe("a repeal on a condition nothing settles", () => {
  it("is named as conditional, not as the section's plain end (49-1032)", () => {
    const f = sectionFinding(
      [
        ev(1990, "100", "add"),
        { year: 2004, chapter: "273", action: "repeal", effective: null, effective_kind: "conditional" },
      ],
      [2020, 2024, 2026],
    );
    expect(f).toContain("Laws 2004, ch. 273 names it for repeal on a condition not known to be met");
    const met = sectionFinding(
      [
        ev(1990, "100", "add"),
        { year: 2004, chapter: "273", action: "repeal", effective_kind: "conditional", condition_met: "2005-01-01" },
      ],
      [],
    );
    expect(met).toContain("Laws 2004, ch. 273 names it for repeal.");
  });
});
