import { describe, expect, it } from "vitest";
import { readerText } from "../src/caveats.ts";
import {
  byBillNaming,
  matchTotal,
  namingWords,
  amendmentHead,
  amendmentParagraphs,
  amendmentDate,
  amendmentWords,
  codeName,
  committeeName,
  hasAmendments,
  titleCase,
  type Amendment,
} from "../src/components/Amendments.tsx";

const row = (over: Partial<Amendment>): Amendment => ({
  session_slug: "49th-legislature-1st-regular-session",
  year: 2009,
  bill: "SB1320",
  act_id: null,
  chamber: "house",
  committee: null,
  floor_sponsor: null,
  strike_everything: false,
  cites: [],
  chars: 100,
  file: "x.pdf",
  source_url: null,
  ...over,
});

const COMMITTEE = `Forty-ninth Legislature

First Regular Session


COMMITTEE ON TRANSPORTATION AND INFRASTRUCTURE

HOUSE OF REPRESENTATIVES AMENDMENTS TO S.B. 1320

(Reference to Senate engrossed bill)

Strike everything after the enacting clause and insert:
1
"Section 1. Section 28-101, Arizona Revised Statutes, is amended to
2
read:
3
28-101. Definitions
`;

const FLOOR = `Forty-ninth Legislature
Biggs
First Regular Session
S.B. 1320

BIGGS FLOOR AMENDMENT

HOUSE OF REPRESENTATIVES AMENDMENTS TO S.B. 1320

(Reference to the TRANSPORTATION AND INFRASTRUCTURE Committee amendment)

Page 3, between lines 25 and 26, insert:
1
"21. "FARM"
MEANS
ANY
LANDS"
2
Renumber to conform
3
Amend title to conform
`;

// 2001: the heading's lines break mid-phrase
const SPLIT = `Forty-fifth Legislature
First Regular Session H.B. 2001
COMMITTEE
ON FAMILY SERVICES
SENATE
AMENDMENTS TO H.B. 2001
(Reference
to House engrossed bill)

Page 1, between lines 1 and 2,
insert:
"Section 1. Section 8-526,`;

// 2024: the staff's explanation comes first
const EXPLAINED = `Amendment explanation prepared by Zack Dean
02/16/2024
Bill Number: S.B. 1231
Shamp Floor Amendment
Reference to: printed bill
Amendment drafted by: Leg Council
FLOOR AMENDMENT EXPLANATION
• Makes a technical correction by inserting existing statutory language omitted
from the bill.
• Renumbers to conform.

- 1 -
Fifty-sixth Legislature
Shamp
Second Regular Session
S.B. 1231
SHAMP FLOOR AMENDMENT
SENATE AMENDMENTS TO S.B. 1231
(Reference to printed bill)

Page 11, strike lines 1 through 3, insert:
1
"D. The board may waive the provisions of subsections A, B and C of
2
this section if any of the following applies:"
`;

describe("the amendment's heading", () => {
  it("names a committee and what the amendment is to", () => {
    const h = amendmentHead(COMMITTEE);
    expect(h.committee).toBe("Transportation and Infrastructure");
    expect(h.sponsor).toBeNull();
    expect(h.chamber).toBe("house");
    expect(h.reference).toBe("the Senate engrossed bill");
    expect(h.explanation).toEqual([]);
    expect(COMMITTEE.slice(h.bodyAt)).toMatch(/^Strike everything/);
  });
  it("names a floor amendment's sponsor and the committee amendment it is to", () => {
    const h = amendmentHead(FLOOR);
    expect(h.committee).toBeNull();
    expect(h.sponsor).toBe("Biggs");
    expect(h.reference).toBe("the Transportation and Infrastructure Committee amendment");
    expect(FLOOR.slice(h.bodyAt)).toMatch(/^Page 3/);
  });
  it("reads a heading broken across lines", () => {
    const h = amendmentHead(SPLIT);
    expect(h.committee).toBe("Family Services");
    expect(h.chamber).toBe("senate");
    expect(h.reference).toBe("the House engrossed bill");
  });
  it("keeps the staff's explanation, one entry per bullet, and does not take its title as the sponsor", () => {
    const h = amendmentHead(EXPLAINED);
    expect(h.sponsor).toBe("Shamp");
    expect(h.explanation).toEqual([
      "Makes a technical correction by inserting existing statutory language omitted from the bill.",
      "Renumbers to conform.",
    ]);
    expect(h.reference).toBe("the printed bill");
  });
});

const PROPOSED_IN = `Forty-fourth Legislature Family
Services
Second Regular Session S.B. 1274
PROPOSED
AMENDMENT
SENATE
AMENDMENTS TO S.B. 1274
(Reference
to printed bill)

Page 1, line 19, strike the insert each applicant s`;

const PROPOSED_NUMBERED = `Forty-sixth Legislature LOPEZ #3
First Regular Session S.B.
1151
PROPOSED AMENDMENT #3
SENATE AMENDMENTS TO
S.B. 1151
(Reference to printed
bill)

Page 11, line 23, strike " summary of its actions"`;

const PROPOSED_BY = `NEW LANGUAGE APPEARS IN UPPER CASE LIKE THIS
Senate Amendments to H.B. 2004
Forty-third Legislature
First Regular Session
PROPOSED AMENDMENT
SENATE AMENDMENTS TO H.B. 2004
(Reference to House engrossed bill)
Page 1, line 23, strike "AND" insert a period
3/21/97
1:48 pm
RS/cmh:FIN
Proposed by Senator Bundgaard`;

describe("a proposed amendment's heading", () => {
  it("reads the committee printed between the legislature and the session, and says it was proposed there", () => {
    const h = amendmentHead(PROPOSED_IN);
    expect(h.committee).toBe("Family Services");
    expect(h.chamber).toBe("senate");
    expect(amendmentWords(row({ status: "proposed", chamber: "senate" }), h)).toBe(
      "Senate amendment proposed in the Family Services committee",
    );
    // a plain legislature line gives no committee
    expect(amendmentHead(COMMITTEE).committee).toBe("Transportation and Infrastructure");
  });
  it("reads one surname printed there as the sponsor, and one committee word as the committee", () => {
    const byName = PROPOSED_IN.replace("Family\nServices", "McClure");
    expect(amendmentHead(byName).committee).toBeNull();
    expect(amendmentHead(byName).sponsor).toBe("McClure");
    expect(amendmentWords(row({ chamber: "senate", committee: "F1-MCCLURE" }), amendmentHead(byName))).toBe(
      "Senate floor amendment by McClure",
    );
    expect(amendmentHead(PROPOSED_IN.replace("Family\nServices", "Ugenti-Rita")).sponsor).toBe("Ugenti-Rita");
    expect(amendmentHead(PROPOSED_IN.replace("Family\nServices", "Finance")).committee).toBe("Finance");
    expect(amendmentHead(PROPOSED_IN.replace("Family\nServices", "Approp")).committee).toBe("Appropriations");
  });
  it("reads a sponsor and number printed there as the sponsor", () => {
    const h = amendmentHead(PROPOSED_NUMBERED);
    expect(h.committee).toBeNull();
    expect(h.sponsor).toBe("Lopez");
    expect(amendmentWords(row({ status: "proposed", chamber: "senate" }), h)).toBe("Senate floor amendment by Lopez");
  });
  it('reads the 1997 foot\'s "Proposed by Senator …" where nothing else names a member', () => {
    const h = amendmentHead(PROPOSED_BY);
    expect(h.committee).toBeNull();
    expect(h.proposedBy).toBe("Bundgaard");
    expect(amendmentWords(row({ status: "proposed", chamber: "senate", committee: "148.FIN" }), h)).toBe(
      "Senate amendment proposed by Bundgaard",
    );
  });
});

const AFTER_SESSION = `NEW LANGUAGE APPEARS IN UPPER CASE LIKE THIS
Senate Amendments to H.B. 2005
Forty-third Legislature
First Regular Session
GOVERNMENT REFORM
SENATE AMENDMENTS TO H.B. 2005
(Reference to House engrossed bill)
Strike everything after the enacting clause and insert:`;

const RULES_REPORT = `RULES COMMITTEE REPORT
ARIZONA HOUSE OF REPRESENTATIVES
Forty-third Legislature - First Regular Session
March 5, 1997
Mr. Speaker:
Your Committee on Rules reports that it has had under consideration
HOUSE CONCURRENT MEMORIAL 2006
and respectfully recommends that the concurrent memorial be
amended as follows:
Page 1, line 4, strike "section" insert "sections"`;

const CODED = `Forty-fifth Legislature WM
First Regular Session H.B. 2016
PROPOSED
HOUSE OF REPRESENTATIVES
AMENDMENTS TO H.B. 2016
(Reference to printed bill)
Strike everything after the enacting clause and
insert:`;

describe("the committee printed after the session, or in a Rules report", () => {
  it("reads the name on its own line between the session and the chamber's heading", () => {
    const h = amendmentHead(AFTER_SESSION);
    expect(h.committee).toBe("Government Reform");
    expect(amendmentWords(row({ chamber: "senate", committee: "GRF.WPD" }), h)).toBe(
      "Senate Government Reform committee amendment",
    );
  });
  it('does not take "PROPOSED AMENDMENT" or a corrected print\'s mark for a committee', () => {
    expect(amendmentHead(PROPOSED_BY).committee).toBeNull();
    expect(
      amendmentHead(AFTER_SESSION.replace("GOVERNMENT REFORM", "CORRECTED\nPROPOSED AMENDMENT")).committee,
    ).toBeNull();
    expect(
      amendmentHead(AFTER_SESSION.replace("GOVERNMENT REFORM", "- C O R R E C T E D -\nTRANSPORTATION")).committee,
    ).toBe("Transportation");
  });
  it("names a Rules committee report's committee", () => {
    expect(amendmentHead(RULES_REPORT).committee).toBe("Rules");
  });
  it("looks a header's committee code up, however it is cased, and leaves one it does not know to the file code", () => {
    expect(amendmentHead(CODED).committee).toBe("Ways and Means");
    expect(amendmentHead(CODED.replace("WM", "Approp")).committee).toBe("Appropriations");
    expect(amendmentHead(CODED.replace("WM", "GRGFA")).committee).toBeNull();
    expect(amendmentWords(row({ committee: "GRGFA.WPD" }), amendmentHead(CODED.replace("WM", "GRGFA")))).toBe(
      "House amendment filed as GRGFA",
    );
  });
  it("committeeName: a code, a word of six letters or more, or a printed name; nothing with figures", () => {
    expect(committeeName("JUD")).toBe("Judiciary");
    expect(committeeName("*** on Rereferral *** Banking, Insurance and Elections")).toBe(
      "Banking, Insurance and Elections",
    );
    expect(committeeName("HEALTH")).toBe("HEALTH");
    expect(committeeName("H.B. 2090")).toBeNull();
    expect(committeeName("Senate Amendments to")).toBeNull();
    expect(committeeName("Education (K-12)")).toBe("Education (K-12)");
  });
});

describe("codeName", () => {
  it("takes azleg.gov's list first, then the files' own headings", () => {
    expect(codeName("FCC")).toBe("Free Conference");
    expect(codeName("jud")).toBe("Judiciary");
    expect(codeName("GHE")).toBe("Government and Higher Education");
    expect(codeName("RAM")).toBeNull();
  });
  it("follows the year and chamber where a code's committee was renamed", () => {
    expect(codeName("TI", 2013, "house")).toBe("Technology and Infrastructure");
    expect(codeName("TI", 2015, "house")).toBe("Transportation and Infrastructure");
    expect(codeName("GOV", 2009, "senate")).toBe("Government Institutions");
    expect(codeName("GOV", 2009, "house")).toBe("Government");
    expect(codeName("ED", 2009, "senate")).toBe("Education Accountability and Reform");
    expect(codeName("MAPS", 2024, "senate")).toBe("Military Affairs, Public Safety and Border Security");
    expect(codeName("MAPS", 2012, "house")).toBe("Military Affairs and Public Safety");
  });
  it("names an amendment from its file code where the text names nothing", () => {
    expect(amendmentWords(row({ committee: "FCC", chamber: "senate" }), null)).toBe(
      "Senate Free Conference committee amendment",
    );
    expect(amendmentWords(row({ committee: "148.FIN", chamber: "senate", status: "proposed" }), null)).toBe(
      "Senate amendment proposed in the Finance committee",
    );
    expect(amendmentWords(row({ committee: "RAM" }), null)).toBe("House amendment filed as RAM");
    // a bare two-letter file code may be a drafter's mark; the Senate's "number.code" form is the committee
    expect(amendmentWords(row({ committee: "WM" }), null)).toBe("House amendment filed as WM");
    expect(amendmentWords(row({ committee: "853.ED", chamber: "senate", status: "proposed", year: 1997 }), null)).toBe(
      "Senate amendment proposed in the Education committee",
    );
    expect(amendmentWords(row({ committee: "FS.WPD", chamber: "senate" }), null)).toBe(
      "Senate Family Services committee amendment",
    );
  });
});

describe("amendmentDate", () => {
  it("reads the drafting stamp's day at the foot, two-digit years in the session's century", () => {
    expect(amendmentDate(PROPOSED_BY, 1997)).toBe("1997-03-21");
    expect(amendmentDate("Amend title to conform\nRUTH\nSOLOMON\n1/27/00\n11:52\nAM", 2000)).toBe("2000-01-27");
    expect(amendmentDate("…\n2/14/2024\n3:10 PM", 2024)).toBe("2024-02-14");
  });
  it("leaves the body's own dates, a stamp from another year, and a text without one", () => {
    expect(amendmentDate("Page 1, line 4, strike 12/31/2030 insert 6/30/2031", 2024)).toBeNull();
    expect(amendmentDate("foot 3/21/97", 2009)).toBeNull();
    expect(amendmentDate(null, 2009)).toBeNull();
  });
});

describe("titleCase", () => {
  it("keeps a Scots surname's inner capital, however the file cased it", () => {
    expect(titleCase("Mccomish")).toBe("McComish");
    expect(titleCase("MCGARR")).toBe("McGarr");
    expect(titleCase("TRANSPORTATION AND INFRASTRUCTURE")).toBe("Transportation and Infrastructure");
    expect(titleCase("Livingston")).toBe("Livingston");
  });
});

describe("sponsorPerson", () => {
  it("links a floor sponsor's surname to the one roster member of the chamber who carries it", async () => {
    const { sponsorPerson } = await import("../src/components/Amendments.tsx");
    const members = [
      { chamber: "house", name: "LIVINGSTON, David", person_id: "livingston-david-50-house" },
      { chamber: "senate", name: "LIVINGSTON, David", person_id: "livingston-david-50-house" },
      { chamber: "house", name: "KAVANAGH, John", person_id: "kavanagh-john-48-house" },
      { chamber: "senate", name: "KAVANAGH, John", person_id: null },
      { chamber: "house", name: "SMITH, Ann", person_id: "smith-ann-1" },
      { chamber: "house", name: "SMITH, Bob", person_id: "smith-bob-2" },
    ];
    expect(sponsorPerson("Livingston", "house", members)).toBe("livingston-david-50-house");
    expect(sponsorPerson("livingston", null, members)).toBe("livingston-david-50-house");
    expect(sponsorPerson("Kavanagh", "senate", members)).toBe("kavanagh-john-48-house");
    expect(sponsorPerson("Smith", "house", members)).toBeNull();
    expect(sponsorPerson("Nobody", "house", members)).toBeNull();
    expect(sponsorPerson("Livingston", "house", undefined)).toBeNull();
  });
});

const named = (committee: string, status = "proposed") =>
  ({ committee, chamber: "house", year: 2025, floor_sponsor: null, strike_everything: false, status }) as Amendment;

describe("a reference to a dated draft", () => {
  it("drops the draft's drafting stamp", () => {
    expect(
      amendmentHead("(Reference to proposed GRIFFIN S/E amendment dated: 2/10/23; 2:57 PM) Page 1", 2023).reference,
    ).toBe("the proposed Griffin S/E amendment");
  });
});

describe("a committee named in full", () => {
  it("is shown by its name as printed, in title case where printed in capitals", () => {
    expect(amendmentWords(named("Artificial Intelligence & Innovation"), null)).toBe(
      "House amendment proposed in the Artificial Intelligence & Innovation committee",
    );
    expect(amendmentWords(named("HEALTH  HUMAN SERVICES", "adopted"), null)).toBe(
      "House Health Human Services committee amendment",
    );
    expect(
      amendmentWords(
        { ...named("NATURAL RESOURCES ENERGY  WATER"), committee_name: "Natural Resources, Energy & Water" },
        null,
      ),
    ).toBe("House amendment proposed in the Natural Resources, Energy & Water committee");
    expect(amendmentWords({ ...named("NREW"), committee_name: "NATURAL RESOURCES, ENERGY & WATER" }, null)).toBe(
      "House amendment proposed in the Natural Resources, Energy & Water committee",
    );
    // a file code stays a code
    expect(amendmentWords(named("RUL.WPD", "adopted"), null)).toBe("House Rules committee amendment");
  });
});

describe("amendmentSponsorId", () => {
  it("takes the index's key for the floor sponsor shown, else the roster's one fit", async () => {
    const { amendmentSponsorId } = await import("../src/components/Amendments.tsx");
    const members = [{ chamber: "senate", name: "GUENTHER, Ken", person_id: "roster-guenther" }];
    const a = { floor_sponsor: "GUENTHER", floor_sponsor_person_id: "guenther-ken-44-senate", chamber: "senate" };
    expect(amendmentSponsorId(a, null, "Guenther", members)).toBe("guenther-ken-44-senate");
    // a heading naming someone else: the key is not theirs
    expect(amendmentSponsorId(a, { sponsor: "Smith", chamber: "senate" }, "Smith", members)).toBeNull();
    expect(amendmentSponsorId({ ...a, floor_sponsor_person_id: null }, null, "Guenther", members)).toBe(
      "roster-guenther",
    );
  });
});

describe("statusWords", () => {
  it("counts the adopted and the proposed, the adopted first, and leaves out a status with none", async () => {
    const { statusWords } = await import("../src/components/Amendments.tsx");
    expect(statusWords([{ status: "adopted" }, { status: "proposed" }, { status: "adopted" }])).toBe(
      "2 adopted, 1 proposed",
    );
    expect(statusWords([{ status: "adopted" }, {}])).toBe("2 adopted");
    expect(statusWords([{ status: "proposed" }])).toBe("1 proposed");
  });
});

describe("amendmentWords", () => {
  it("prefers the heading, then the sponsor field, then the file's code", () => {
    expect(amendmentWords(row({ strike_everything: true }), amendmentHead(COMMITTEE))).toBe(
      "House Transportation and Infrastructure committee strike-everything amendment",
    );
    expect(amendmentWords(row({}), amendmentHead(FLOOR))).toBe("House floor amendment by Biggs");
    expect(amendmentWords(row({ chamber: "senate", floor_sponsor: "Shamp" }), null)).toBe(
      "Senate floor amendment by Shamp",
    );
    expect(amendmentWords(row({ committee: "F1-BROPHYMCGEE" }), null)).toBe("House floor amendment by Brophymcgee");
    expect(amendmentWords(row({ committee: "RUL.WPD", chamber: null }), null)).toBe("Rules committee amendment");
    expect(amendmentWords(row({ committee: "YEE0759", chamber: null }), null)).toBe("amendment filed as YEE0759");
  });
});

describe("amendmentParagraphs", () => {
  it("drops the print's line numbers and runs wrapped lines together", () => {
    const h = amendmentHead(FLOOR);
    expect(amendmentParagraphs(FLOOR, h.bodyAt)).toEqual([
      "Page 3, between lines 25 and 26, insert:",
      '"21. "FARM" MEANS ANY LANDS"',
      "Renumber to conform",
      "Amend title to conform",
    ]);
  });
  it("opens a paragraph at a section, a statute's heading, a subsection or a paragraph label", () => {
    const h = amendmentHead(COMMITTEE);
    expect(
      amendmentParagraphs(
        COMMITTEE +
          'In this title, unless the\n4\ncontext otherwise requires:\n5\n1. "Alcohol" means any\n6\n(a) The number of grams\n',
        h.bodyAt,
      ),
    ).toEqual([
      "Strike everything after the enacting clause and insert:",
      '"Section 1. Section 28-101, Arizona Revised Statutes, is amended to read:',
      "28-101. Definitions In this title, unless the context otherwise requires:",
      '1. "Alcohol" means any',
      "(a) The number of grams",
    ]);
  });
  it("drops each page's running head and number", () => {
    expect(
      amendmentParagraphs(
        "(c) An ambulance.\nHouse Amendments to S.B. 1320\n-2-\n(d) Any other ambulance\nthat is authorized.",
      ),
    ).toEqual(["(c) An ambulance.", "(d) Any other ambulance that is authorized."]);
  });
  it("breaks at the 1999 pages' ++ marks and at blank lines", () => {
    expect(
      amendmentParagraphs("45-2601\n.\n++\nDeclaration of policy\n++\nA. THE LEGISLATURE FINDS\n\nB. Next"),
    ).toEqual(["45-2601 .", "Declaration of policy", "A. THE LEGISLATURE FINDS", "B. Next"]);
  });
});

describe("titleCase and hasAmendments", () => {
  it("cases a printed heading, keeping small words down", () => {
    expect(titleCase("WAYS & MEANS")).toBe("Ways & Means");
    expect(titleCase("FEDERALISM, MILITARY AFFAIRS & ELECTIONS")).toBe("Federalism, Military Affairs & Elections");
    expect(titleCase("HEALTH AND HUMAN SERVICES")).toBe("Health and Human Services");
    expect(titleCase("Shamp")).toBe("Shamp");
  });
  it("asks from the 43rd Legislature (1997) on, by slug or year", () => {
    expect(hasAmendments("43rd-legislature-1st-regular-session")).toBe(true);
    expect(hasAmendments("42nd-legislature-2nd-regular-session")).toBe(false);
    expect(hasAmendments("1997")).toBe(true);
    expect(hasAmendments("1996")).toBe(false);
  });
  it("drops the line numbers the newer files print at the start of each line", () => {
    const t =
      '1 Strike everything after the enacting clause and insert:\n\n2 "Section 1. Title 25, chapter 4, article 1, Arizona Revised\n3 Statutes, is amended by adding section 25-419, to read:\n\n4 25-419. Therapeutic intervention; payment; prohibition;\n\n5 definition\n6\n7\n\nA. NOTWITHSTANDING ANY OTHER LAW, A COURT SHALL NOT\n\n9 ORDER A PARTY TO PAY.';
    expect(amendmentParagraphs(t)).toEqual([
      "Strike everything after the enacting clause and insert:",
      '"Section 1. Title 25, chapter 4, article 1, Arizona Revised Statutes, is amended by adding section 25-419, to read:',
      "25-419. Therapeutic intervention; payment; prohibition;",
      "definition",
      "A. NOTWITHSTANDING ANY OTHER LAW, A COURT SHALL NOT",
      "ORDER A PARTY TO PAY.",
    ]);
  });
});

const amend = (
  session_slug: string,
  year: number,
  bill: string,
  chamber: string | null,
  strike = false,
  act_id: number | null = null,
) =>
  ({
    session_slug,
    year,
    bill,
    chamber,
    strike_everything: strike,
    act_id,
    committee: null,
    floor_sponsor: null,
    cites: [],
    chars: 0,
    file: "",
    source_url: null,
  }) as Amendment;

describe("the bills whose amendments name a section", () => {
  it("groups by bill, newest session first", () => {
    const g = byBillNaming([
      amend("52nd-legislature-1st-regular-session", 2015, "SB1257", "house"),
      amend("57th-legislature-1st-regular-session", 2025, "SB1604", "senate"),
      amend("57th-legislature-1st-regular-session", 2025, "HB2742", "senate"),
      amend("57th-legislature-1st-regular-session", 2025, "SB1604", "house"),
    ]);
    expect(g.map((b) => `${b[0].bill}:${b.length}`)).toEqual(["HB2742:1", "SB1604:2", "SB1257:1"]);
  });
  it("says the chambers and the strike-everything amendments in words", () => {
    expect(namingWords([amend("s", 2025, "b", "senate"), amend("s", 2025, "b", "senate")])).toBe("2 Senate");
    expect(namingWords([amend("s", 2025, "b", "house"), amend("s", 2025, "b", "senate", true)])).toBe(
      "one House, one Senate; one struck everything",
    );
    expect(namingWords([amend("s", 2025, "b", "senate", true)])).toBe("one Senate, striking everything");
    expect(namingWords([amend("s", 2025, "b", null), amend("s", 2025, "b", "house", true)])).toBe(
      "2 amendments; one struck everything",
    );
  });
  it("reads how many match from the tool's cut note", () => {
    const cut = "714 amendments match; 500 returned from 0 (newest first): use `offset` or `newest_first`.";
    expect(matchTotal([{ code: "truncated", text: cut }])).toBe(714);
    expect(readerText("truncated", cut)).toBe("714 amendments match; the first 500 are shown, newest first.");
    expect(readerText("truncated", cut.replace("from 0 (newest", "from 500 (oldest"))).toBe(
      "714 amendments match; 500 of them from number 501 on are shown, oldest first.",
    );
    expect(matchTotal([{ code: "parser_recall", text: "x" }])).toBe(0);
    expect(matchTotal(undefined)).toBe(0);
  });
});
