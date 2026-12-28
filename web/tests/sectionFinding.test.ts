import { describe, expect, it } from "vitest";
import { currentEvents, firstAdd, pointLabel, sectionFinding, sectionVitals } from "../src/routes/Section.tsx";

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

const dated = (year: number, chapter: string, action: string, effective: string) => ({
  year,
  chapter,
  action,
  effective,
});

describe("an earlier act's repeal that takes effect after the add", () => {
  it("31-283: the 2022 act's repeal from 2030 ends the section the 2023 act added", () => {
    const events = [dated(2023, "71", "add", "2023-10-30"), dated(2022, "44", "repeal", "2030-07-01")];
    expect(currentEvents(events)).toHaveLength(2);
    expect(sectionFinding(events, [2024, 2026])).toBe(
      "Added by Laws 2023, ch. 71; Laws 2022, ch. 44 names it for repeal; its text is held in 2 compilations, 2024 to 2026.",
    );
  });
  it("16-1122: an earlier section's repeal and re-add stay apart from the repeal set for after the add", () => {
    const events = [
      dated(1986, "326", "add", "1986-05-08"),
      dated(1989, "2", "repeal", "1989-03-20"),
      dated(1989, "2", "add", "1989-03-20"),
      dated(1986, "326", "repeal", "1991-07-01"),
    ];
    expect(currentEvents(events).map((x) => `${x.year} ${x.action} ${x.effective}`)).toEqual([
      "1989 add 1989-03-20",
      "1986 repeal 1991-07-01",
    ]);
  });
  it("a repeal in force before the add still ends the earlier section", () => {
    const events = [
      dated(1960, "1", "add", "1960-06-01"),
      dated(1981, "2", "repeal", "1981-01-01"),
      dated(1997, "4", "add", "1997-07-21"),
    ];
    expect(currentEvents(events).map((x) => x.year)).toEqual([1997]);
  });
  it("42-1342: the renumbering in force last ends it, in the tool's order by day", () => {
    const events = [
      dated(1997, "4", "add", "1997-07-21"),
      dated(1998, "1", "add", "1998-07-08"),
      dated(1998, "1", "renumber", "1998-07-08"),
      dated(1998, "1", "add", "1998-07-09"),
      dated(1998, "1", "renumber", "1998-07-09"),
      { ...dated(1997, "150", "renumber", "1999-01-01"), new_number: "42-5030.01" },
    ];
    expect(currentEvents(events).at(-1)).toMatchObject({ year: 1997, chapter: "150" });
    expect(sectionFinding(events, [])).toContain("Laws 1997, ch. 150 renumbers it as 42-5030.01");
  });
  it("names a special session's act with its session", () => {
    const events = [
      dated(1997, "4", "add", "1997-07-21"),
      { ...dated(1998, "1", "renumber", "1999-01-01"), session_slug: "43rd-legislature-5th-special-session" },
    ];
    expect(sectionFinding(events, [])).toContain("Laws 1998, 5th Special Session, ch. 1 renumbers it");
  });
  it("names a special session printed with no ordinal (1912), whose chapters a regular session's share", () => {
    const events = [{ ...dated(1912, "5", "add", "1912-08-01"), session_slug: "1st-legislature-special-session" }];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1912, Special Session, ch. 5.");
    const regular = [{ ...dated(1912, "5", "add", "1912-06-01"), session_slug: "1st-legislature-regular-session" }];
    expect(sectionFinding(regular, [])).toBe("Added by Laws 1912, ch. 5.");
  });
});

const u = (
  year: number,
  chapter: string,
  action: string,
  effective: string,
  act_id?: number,
  act_section?: string,
) => ({
  year,
  chapter,
  action,
  effective,
  act_id,
  act_section,
});

describe("sectionFinding, one act ending the earlier section and bringing in a new one on other days", () => {
  it("36-564: Laws 1978, ch. 198 repeals the old section from 1979 (§ 27) and adds the new one in 1978 (§ 28)", () => {
    const events = [
      u(1970, "168", "add", "1970-08-11", 1, "3"),
      u(1974, "185", "add", "1974-08-09", 2, "2"),
      u(1978, "198", "add", "1978-09-03", 8547, "28"),
      u(1978, "198", "repeal", "1979-01-01", 8547, "27"),
      u(1981, "195", "amend", "1981-07-25", 3, "16"),
      u(2014, "215", "amend", "2014-07-24", 4, "128"),
    ];
    expect(sectionFinding(events, [1999, 2026])).toBe(
      "Added by Laws 1978, ch. 198 and amended by 2 acts since, the last Laws 2014, ch. 215; its text is held in 2 compilations, 1999 to 2026.",
    );
  });
  it("3-3498: Laws 2016, ch. 232, § 24 renumbers the old section away in August and 3-3499 in from July", () => {
    const events = [
      { ...u(2015, "244", "renumber_in", "2016-07-01", 1, "2"), new_number: "41-2127" },
      { ...u(2016, "232", "renumber", "2016-08-06", 22537, "24"), new_number: "3-3497" },
      { ...u(2016, "232", "renumber_in", "2016-07-01", 22537, "24"), new_number: "3-3499" },
      u(2016, "232", "amend", "2016-07-01", 22537, "29"),
    ];
    expect(currentEvents(events).map((x) => x.action)).toEqual(["renumber_in", "amend"]);
    expect(sectionFinding(events, [2023, 2026])).toBe(
      "Renumbered to this number from 3-3499 and amended by Laws 2016, ch. 232; its text is held in 2 compilations, 2023 to 2026.",
    );
  });
  it("13-603: the act that moved it and amended it is left out of the count of acts since", () => {
    const events = [
      { ...u(1978, "201", "renumber_in", "1978-10-01", 3, "98"), new_number: "13-703" },
      u(1978, "201", "amend", "1978-10-01", 3, "100"),
      u(1983, "123", "amend", "1983-07-27", 4, "1"),
      u(2018, "203", "amend", "2018-08-03", 5, "1"),
    ];
    expect(sectionFinding(events, [])).toBe(
      "Renumbered to this number from 13-703 and amended by Laws 1978, ch. 201, and by 2 acts since, the last Laws 2018, ch. 203.",
    );
    expect(sectionFinding(events.slice(0, 3), [])).toBe(
      "Renumbered to this number from 13-703 and amended by Laws 1978, ch. 201, and by Laws 1983, ch. 123 since.",
    );
  });
  it("keeps the act's own sunset in a later unit, and a same-act end where no earlier section held the number", () => {
    // 15-817's shape: added, and repealed from a later day by a later unit of the same act
    expect(
      sectionFinding([u(2006, "358", "add", "2006-09-21", 9, "4"), u(2006, "358", "repeal", "2011-07-01", 9, "9")], []),
    ).toBe("Added by Laws 2006, ch. 358, which also names it for repeal.");
    // an earlier unit's repeal with nothing before the act concerns no earlier section
    expect(
      sectionFinding([u(2011, "218", "repeal", "2013-01-01", 7, "1"), u(2011, "218", "add", "2011-07-20", 7, "2")], []),
    ).toBe("Added by Laws 2011, ch. 218, which also names it for repeal.");
  });
});

// rows as the candidate of 2026-12-13 serves them (9247fd23)
const sv = (
  year: number,
  chapter: string,
  action: string,
  effective: string | null,
  act_id: number,
  act_section: string,
  more: Record<string, unknown> = {},
) => ({ year, chapter, action, effective, act_id, act_section, ...more });

describe("currentEvents tells sections apart by the day each change takes effect, not the act's year", () => {
  it("31-283: Laws 2022, ch. 44's repeal from 2030 ends the section Laws 2023, ch. 71 added", () => {
    const events = [
      sv(2023, "71", "add", "2023-10-30", 25008, "1"),
      sv(2022, "44", "repeal", "2030-07-01", 24585, "14", { scope: "Title 31, chapter 2, article 6" }),
    ];
    expect(currentEvents(events)).toHaveLength(2);
    expect(sectionFinding(events, [])).toBe("Added by Laws 2023, ch. 71; Laws 2022, ch. 44 names it for repeal.");
  });
  it("28-1594.04: Laws 1995, ch. 132's repeal from 1997 ends the section Laws 1996, ch. 206 added in 1996", () => {
    const events = [
      sv(1994, "217", "add", "1994-07-17", 1, "2"),
      sv(1996, "206", "repeal", "1996-07-20", 2, "3"),
      sv(1996, "206", "add", "1996-07-20", 2, "4"),
      sv(1995, "132", "repeal", "1997-10-01", 3, "1", { scope: "Title 28" }),
      sv(1996, "206", "repeal", "2007-01-01", 2, "8", { never_took_effect: {}, basis: "as added by this act" }),
    ];
    expect(currentEvents(events).map((x) => `${x.year} ${x.chapter} ${x.action}`)).toEqual([
      "1996 206 add",
      "1995 132 repeal",
      "1996 206 repeal",
    ]);
    expect(sectionFinding(events, [])).toBe("Added by Laws 1996, ch. 206; Laws 1995, ch. 132 names it for repeal.");
  });
  it("49-761.01: the adding act's repeal 'as added by this act' on the add's day is of the section added", () => {
    const events = [
      sv(1994, "273", "add", "1994-04-24", 4, "6"),
      sv(1994, "273", "repeal", "1994-04-24", 4, "26", { basis: "as added by this act" }),
      sv(1995, "261", "amend", "1995-07-13", 5, "6"),
      sv(1996, "171", "repeal", "1996-07-20", 6, "8"),
    ];
    expect(currentEvents(events)).toHaveLength(4);
  });
  it("28-1112: a later act's renumbering on the add's day ends the section added", () => {
    const events = [
      sv(1995, "132", "add", "1997-10-01", 3, "3"),
      { ...sv(1996, "76", "renumber", "1997-10-01", 7, "7"), new_number: "28-2412" },
    ];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1995, ch. 132; Laws 1996, ch. 76 renumbers it as 28-2412.");
  });
  it("12-820.03: a repeal the voters rejected ended nothing", () => {
    const events = [
      sv(1984, "285", "add", "1984-08-03", 8, "3"),
      sv(1993, "1", "add", "1993-09-02", 9, "2", { session_slug: "41st-legislature-4th-special-session" }),
      sv(1993, "90", "repeal", null, 10, "7", { effective_kind: "rejected" }),
      sv(2017, "253", "amend", "2017-08-09", 11, "1"),
    ];
    expect(sectionFinding(events, [])).toBe("Added by Laws 1984, ch. 285 and amended by Laws 2017, ch. 253.");
  });
  it("34-609: a section renumbered to the number says so", () => {
    const events = [
      { ...sv(2010, "283", "renumber", "2010-07-29", 12, "12"), new_number: "34-611" },
      { ...sv(2010, "283", "renumber_in", "2010-07-29", 12, "12"), new_number: "34-607" },
      sv(2022, "31", "amend", "2022-09-24", 13, "5"),
    ];
    expect(sectionFinding(events, [])).toBe(
      "Renumbered to this number from 34-607 by Laws 2010, ch. 283 and amended by Laws 2022, ch. 31.",
    );
  });
});

describe("an amendment in force before the add's own day", () => {
  it("49-542.03: Laws 1994, ch. 353 amends what Laws 1993, 6th Special Session, ch. 1 adds from 1995", () => {
    const events = [
      sv(1994, "353", "amend", "1994-04-26", 14, "24"),
      sv(1993, "1", "add", "1995-01-01", 15, "27", { session_slug: "41st-legislature-6th-special-session" }),
      sv(1995, "97", "amend", "1995-07-13", 16, "2"),
    ];
    expect(sectionFinding(events, [])).toBe(
      "Added by Laws 1993, 6th Special Session, ch. 1 and amended by 2 acts since, the last Laws 1995, ch. 97.",
    );
  });
  it("an amendment enacted before the add stays the number's earlier text (11-804's shape)", () => {
    const events = [
      sv(2009, "100", "repeal", "2009-09-01", 17, "1"),
      sv(2010, "175", "amend", "2010-07-29", 18, "3"),
      sv(2010, "244", "add", "2010-07-29", 19, "1"),
    ];
    expect(sectionFinding(events, [])).toBe(
      "Added by Laws 2010, ch. 244 (Laws 2010, ch. 175 amended the number's earlier text).",
    );
  });
});

describe("an add whose condition failed (40-101)", () => {
  // Laws 1972, ch. 87 added and repealed 40-101 on a constitutional amendment that never passed
  const failed = [
    { year: 1968, chapter: "176", action: "amend", effective: null, effective_kind: "conditional" },
    {
      year: 1972,
      chapter: "87",
      action: "add",
      act_section: "73",
      effective: null,
      effective_kind: "conditional",
      condition_failed: "x",
    },
    {
      year: 1972,
      chapter: "87",
      action: "repeal",
      act_section: "72",
      effective: null,
      effective_kind: "conditional",
      condition_failed: "x",
    },
    { year: 2016, chapter: "289", action: "amend", effective: "2016-08-06", effective_kind: "general" },
  ] as any[];
  it("the vitals name no add and count the same amendments as the finding", () => {
    const v = Object.fromEntries(sectionVitals(failed, [2016]).map((c) => [c.label, c.value]));
    expect(v["Added"]).toBeNull();
    expect(v["Amended"]).toBe("2");
    expect(sectionFinding(failed, [2016])).toMatch(/2 acts/);
  });
  it("firstAdd skips an add that never took effect", () => {
    expect(
      firstAdd([
        { year: 2018, action: "add", never_took_effect: {} },
        { year: 2019, action: "add" },
      ] as any[])?.year,
    ).toBe(2019);
  });
});
