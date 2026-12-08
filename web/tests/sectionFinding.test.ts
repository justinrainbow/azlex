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
