import { describe, expect, it } from "vitest";
import { amendmentHead, type Amendment } from "../src/components/Amendments.tsx";
import { adoptedBy, strikerSubject, trimHeading } from "../src/components/Strikers.tsx";

const HEAD = "COMMITTEE ON EDUCATION HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2029\n(Reference to printed bill)\n\n";

describe("what a strike-everything amendment puts in", () => {
  it("reads the first statute's number and heading, in the 2025 layout with line numbers", () => {
    expect(
      strikerSubject(
        `${HEAD}1 Strike everything after the enacting clause and insert:\n\n2 "Section 1. Title 25, chapter 4, article 1, Arizona Revised\n3 Statutes, is amended by adding section 25-419, to read:\n\n4 25-419. Therapeutic intervention; payment; prohibition;\n\n5 definition\n6\n\nA. NOTWITHSTANDING ANY OTHER LAW, A COURT SHALL NOT`,
      ),
    ).toEqual({ section: "25-419", heading: "Therapeutic intervention; payment; prohibition; definition" });
  });
  it("reads the 1999 files, which wrap the strike line and print the number twice", () => {
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the\nenacting clause and insert:\n"Section 1. Section\n46-299, Arizona Revised Statutes, is amended to read:\n46-299 46-299 . Jobs program; definition\nA. As a condition of eligibility`,
      ),
    ).toEqual({ section: "46-299", heading: "Jobs program; definition" });
  });
  it("prefers a statute's heading to a provision's text, and takes a session law's own heading otherwise", () => {
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section 1. Subject to the requirements of article IV, part 1, section 1, Constitution of Arizona, this act applies.\nSec. 2. Section 36-2803.01, Arizona Revised Statutes, is amended to read:\n36-2803.01. New dispensary registration certificates; issuance\nA. THE DEPARTMENT`,
      ),
    ).toEqual({ section: "36-2803.01", heading: "New dispensary registration certificates; issuance" });
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section 1. Statewide health care insurance plan task force\nA. The statewide health care insurance plan task force is established`,
      ),
    ).toEqual({ section: null, heading: "Statewide health care insurance plan task force" });
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section 1. County fire district assistance tax; levy limit 2012 through 2014 For purposes of determining a fire district levy limit`,
      ),
    ).toEqual({ section: null, heading: "County fire district assistance tax; levy limit 2012 through 2014" });
  });
  it("names a new chapter, an appropriations act's section, and a resolution's first words", () => {
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section 1. Title 36, Arizona Revised Statutes, is amended by adding chapter 10, to read: CHAPTER 10. GENETIC TESTING ARTICLE 1. GENERAL PROVISIONS\nSTART_STATUTE 36-1001. Definitions\nIn this chapter`,
      ),
    ).toEqual({ section: "36-1001", heading: "Definitions" });
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section 1. Title 36, Arizona Revised Statutes, is amended by adding chapter 10, to read: CHAPTER 10. GENETIC TESTING\n1. "AUTHORIZED REPRESENTATIVE" MEANS a person`,
      ),
    ).toEqual({ section: null, heading: "Genetic Testing" });
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the enacting clause and insert:\n"Section AUTONUM 1. Laws 1999, first special session, chapter 1, section 30, is amended to read:\nSec.|30.|| STATE BOARD OF EDUCATION AND SUPERINTENDENT OF PUBLIC INSTRUCTION State board of education 1999-00 2000-01 FTE positions 3.0 3.0`,
      ),
    ).toEqual({
      section: null,
      heading:
        "Laws 1999, first special session, chapter 1, section 30, State Board of Education and Superintendent of Public Instruction",
    });
    expect(
      strikerSubject(
        `${HEAD}Strike everything after the resolving clause and insert: "Whereas, the State of Arizona maintains a sovereign interest in the water of the Colorado river; and`,
      ),
    ).toEqual({
      section: null,
      heading: "Whereas, the State of Arizona maintains a sovereign interest in the water of the Colorado river; and",
    });
    expect(strikerSubject(null)).toBeNull();
  });
  it("opens the tab with the count of adopted or offered strikers, their bills and their acts", async () => {
    const { strikerWords } = await import("../src/components/Strikers.tsx");
    expect(strikerWords("adopted", 12, 11, 9)).toBe(
      "12 strike-everything amendments were adopted this session, on 11 bills, 9 of which are linked to the act they became.",
    );
    expect(strikerWords("proposed", 1, 1, 1)).toBe(
      "1 strike-everything amendment was offered this session, on one bill, 1 of which is linked to the act it became.",
    );
  });

  it("says who adopted it without the word amendment", () => {
    const a = { chamber: "senate", committee: "RUL.WPD", floor_sponsor: null, strike_everything: true } as Amendment;
    expect(
      adoptedBy(a, { committee: "Health", sponsor: null, chamber: null, reference: null, explanation: [], bodyAt: 0 }),
    ).toBe("Senate Health committee");
    expect(adoptedBy({ ...a, floor_sponsor: "BIGGS" }, null)).toBe("Senate floor, by Biggs");
    expect(adoptedBy(a, null)).toBe("Senate Rules committee");
    // a code whose committee was renamed follows the session's year
    const ti = `Forty-ninth Legislature TI\nFirst Regular Session H.B. 2001\nHOUSE OF REPRESENTATIVES\nAMENDMENTS TO H.B. 2001\n(Reference to printed bill)\nPage 1, line 2, strike "a"`;
    expect(adoptedBy({ ...a, chamber: "house", committee: "TI" }, amendmentHead(ti, 2009))).toBe(
      "House Transportation and Infrastructure committee",
    );
    expect(adoptedBy({ ...a, chamber: "house", committee: "TI" }, amendmentHead(ti, 2013))).toBe(
      "House Technology and Infrastructure committee",
    );
    expect(adoptedBy({ ...a, committee: "RAM" }, null)).toBe("Senate, filed as RAM");
    expect(adoptedBy({ ...a, committee: null }, null)).toBe("Senate");
  });
  it("cuts a heading where the text begins", () => {
    expect(trimHeading("Red light running A violation of article 3")).toBe("Red light running");
    expect(trimHeading("Eligibility; options A. The following")).toBe("Eligibility; options");
    expect(trimHeading("Powers of board THE BOARD OF SUPERVISORS")).toBe("Powers of board");
    expect(trimHeading('[20-3103.] Denial of claims; review of claims"')).toBe("Denial of claims; review of claims");
  });
});
