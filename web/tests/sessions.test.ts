// the fixtures' types: each fixture is cast to the type its function takes, so a field of the wrong type fails here
import { fixture } from "./fixture.ts";
import { governorHow } from "../src/components/SessionEntry.tsx";
import type { ActLink, Figures, Line } from "../src/components/Appropriations.tsx";
import type { Candidate } from "../src/components/Elections.tsx";
import type { ExecRow, Reorg } from "../src/components/ExecBudget.tsx";
import type { Vote } from "../src/components/Votes.tsx";
import type { AgencyYear, NamedLine } from "../src/routes/AgencyMoney.tsx";
import { describe, expect, it } from "vitest";
import {
  againstWords,
  againstYearWords,
  askFinding,
  askVitals,
  askYearParts,
  askFiscalYears,
  asks,
  askYearWords,
  changeWords,
  sortAsks,
} from "../src/routes/GovernorBudget.tsx";
import { ApiError } from "../src/api.ts";
import { billQuery, spanYears } from "../src/components/Votes.tsx";
import { axisDollars, dollarSteps } from "../src/components/Chart.tsx";
import {
  agencyFinding,
  namesPrinted,
  namesWords,
  otherKeysPrinted,
  otherKeyWords,
  spaceLabels,
} from "../src/routes/AgencyMoney.tsx";
import {
  askDifference,
  askWords,
  askYears,
  execAgencies,
  execYearWords,
  fromThousands,
  reorgsOf,
  reorgWords,
} from "../src/components/ExecBudget.tsx";
import { electionWords, filingDate, filingsByOffice, filingStatus, partyOf } from "../src/components/Filings.tsx";
import { appropriationsWords, currentStats, refreshedParts } from "../src/routes/Dashboard.tsx";
import {
  lineGroup,
  linkNote,
  matchedAgencies,
  matchLines,
  noMatchWords,
  notHeldWords,
  yearWords,
  yearDetail,
  againstPriorWords,
  orderAgencies,
  orderWords,
  agencyRows,
} from "../src/routes/Appropriations.tsx";
import { failureWords } from "../src/components/Failed.tsx";
import {
  actLines,
  actMoneyWords,
  agencyName,
  shortDollars,
  bigDollars,
  byDivision,
  fiscalYearWords,
  linkWords,
  reportName,
  budgetActs,
  budgetActWords,
  fundWords,
} from "../src/components/Appropriations.tsx";
import { noteWords } from "../src/routes/Sessions.tsx";
import { candidaciesWords, officeRuns } from "../src/routes/People.tsx";
import { countWords, searchedWords } from "../src/routes/Search.tsx";
import { candidateName, personRaceRows, sameRace, seatConflict, settleWinners } from "../src/components/Elections.tsx";
import { compVitals, shapeWords, sourceWords, yearRuns } from "../src/routes/Compilations.tsx";
import { titleNameIn, titleNameRuns, titleNames } from "../src/titleNames.ts";
import { elapsedWords, niceStep, pipelineFinding, pipelineVitals, quietWords } from "../src/routes/Pipeline.tsx";
import {
  absentWords,
  careerWords,
  heldFor,
  legislatureRuns,
  officeLabel,
  termChangeWords,
} from "../src/routes/Person.tsx";
import { actKeyLabel, actLabel } from "../src/components/Text.tsx";
import { rosterDate, rosterLabel, seatGroups, seatRows, seatSession } from "../src/components/Seats.tsx";
import {
  descriptionByOcr,
  electionYear,
  measureKind,
  voterProtected,
  votesFrom,
  measureWords,
  scopeRereadNote,
  yesShare,
  type Measure,
} from "../src/components/Measures.tsx";
import { kindVital, measureOutcome, measureVitals } from "../src/routes/Documents.tsx";
import { dateSourceWords, effectiveSourceWords, noGeneralDate } from "../src/sessionDates.ts";

describe("noteWords", () => {
  it("names the Wayback Machine in a session's note", () => {
    expect(noteWords("acts from azleg.gov chaptered versions (live and Wayback), all 264 chapters held")).toBe(
      "acts from azleg.gov chaptered versions (live and the Wayback Machine), all 264 chapters held",
    );
    expect(noteWords("read from the volume (2 readings, OCR)")).toBe("read from the volume (2 readings, OCR)");
  });
});

describe("session date sources", () => {
  it("puts how a date is known beside it, and nothing for the printed volume", () => {
    expect(dateSourceWords("volume")).toBeNull();
    expect(dateSourceWords("unverified")).toBe("not yet verified");
    expect(dateSourceWords("news")).toBe("news reports");
    expect(effectiveSourceWords("computed")).toBe("91 days after sine die");
    expect(effectiveSourceWords("council")).toBe("Legislative Council's date");
    expect(effectiveSourceWords("none")).toBeNull();
    expect(noGeneralDate({ general_effective_date: null, general_effective_date_source: "none" })).toBe(true);
    expect(noGeneralDate({ general_effective_date: null, general_effective_date_source: null })).toBe(false);
  });
});

describe("ballot measure descriptions", () => {
  it("drops a resolution's preamble and shouting from an act title, and flags one read off a scan", () => {
    expect(
      measureWords({
        description:
          "HOUSE CONCURRENT RESOLUTION 2001 A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION",
        description_source: "act title",
      }),
    ).toBe("Proposing an amendment to the constitution");
    expect(
      descriptionByOcr({ description: "Rating to taxation", description_source: null, votes_source: "glm-ocr" }),
    ).toBe(true);
    expect(
      descriptionByOcr({
        description: "Relating To Voter Identification",
        description_source: null,
        votes_source: "Secretary of State canvass",
      }),
    ).toBe(false);
    expect(
      descriptionByOcr({ description: "Proposing", description_source: "act title", votes_source: "page OCR" }),
    ).toBe(false);
    // the index's own description_source (4b5d517) decides where it gives one
    expect(
      descriptionByOcr({
        description: "Rating",
        description_source: "printed results (OCR)",
        votes_source: "Secretary of State",
      }),
    ).toBe(true);
    expect(
      descriptionByOcr({ description: "Fire districts", description_source: "council memo", votes_source: "page OCR" }),
    ).toBe(false);
    // the 2024 and 2026 generals' wording from the canvass file (4403466c): not flagged, and set in sentence case
    const canvass = {
      description: "Proposed Amendment To The Constitution By The Legislature Relating To Elections",
      description_source: "ballot wording (Secretary of State's canvass)",
      votes_source: "Secretary of State canvass",
    };
    expect(descriptionByOcr(canvass)).toBe(false);
    expect(measureWords(canvass)).toBe(
      "Proposed amendment to the Constitution by the Legislature relating to elections",
    );
  });
});

describe("officeRuns", () => {
  it("joins an office's years into runs, one row per office and name", () => {
    const rows = [1965, 1966, 1967, 1968, 1993].map((year) => ({
      year,
      session_slug: `s${year}`,
      body: "State",
      office: "Attorney General",
      name_printed: "Darrell F. Smith",
    }));
    const [o] = officeRuns(rows);
    expect(o.runs).toEqual([
      { first: 1965, last: 1968, slug: "s1965" },
      { first: 1993, last: 1993, slug: "s1993" },
    ]);
  });
});

describe("search notes", () => {
  it("says what each list searched without the index's words, and when the limit was reached", () => {
    expect(searchedWords("newest snapshot text of each section (year bounds apply to that snapshot's year)")).toBe(
      "Searched: each section's newest compiled text; From and To narrow it by that compilation's year.",
    );
    expect(searchedWords("act units of sessions from 1997 on (year bounds apply to the session year)")).toContain(
      "each act from 1997 on",
    );
    expect(countWords(50)).toBe("the 50 best matches");
    expect(countWords(7)).toBe("7");
  });
});

describe("candidaciesWords", () => {
  it("counts a name's races and what it won", () => {
    const rows = [2010, 2010, 2018, 2026].map((election_year) => ({ election_year }));
    expect(candidaciesWords({ primaries_won: 2, generals_won: 0 }, rows)).toBe(
      "4 races from 2010 to 2026, winning 2 primaries",
    );
    expect(candidaciesWords({}, [{ election_year: 2012 }])).toBe("1 race in 2012");
  });
});

const row = (election: string, party: string, candidate: string) =>
  ({ election, office: "U.S. Senator", district: null, party, candidate }) as Candidate;

describe("sameRace", () => {
  it("is one primary per party, and the general across parties", () => {
    expect(sameRace(row("2010 Primary", "DEM", "A"), row("2010 Primary", "REP", "B"))).toBe(false);
    expect(sameRace(row("2010 Primary", "DEM", "A"), row("2010 Primary", "DEM", "B"))).toBe(true);
    expect(sameRace(row("2010 General", "DEM", "A"), row("2010 General", "REP", "B"))).toBe(true);
  });
});

describe("settleWinners", () => {
  it("unmarks a roster-filled recall winner beside the canvass's winner", () => {
    const base = { election: "2011 Recall", office: "State Senator", district: 18, party: null } as Candidate;
    const rows = settleWinners([
      { ...base, candidate: "Jerry Lewis", winner: true, winner_by: "canvass" },
      { ...base, candidate: "Russell Pearce", winner: true, winner_by: "roster" },
    ]);
    expect(rows.map((r) => r.winner)).toEqual([true, false]);
    // a roster winner in a regular general keeps its mark
    const general = { ...base, election: "2010 General" };
    expect(settleWinners([{ ...general, candidate: "A", winner: true, winner_by: "roster" }])[0].winner).toBe(true);
  });
});

describe("candidateName and officeLabel", () => {
  it("cases a name the canvass printed in capitals, and says a seat in Congress is one", () => {
    expect(candidateName("KYRSTEN SINEMA")).toBe("Kyrsten Sinema");
    expect(candidateName("JOHN MCCAIN")).toBe("John McCain");
    expect(candidateName("Rodney Glassman")).toBe("Rodney Glassman");
    expect(officeLabel("Congress", "Senator")).toBe("U.S. Senator");
    expect(officeLabel("State", "Governor")).toBe("Governor");
  });
});

describe("personRaceRows", () => {
  it("adds the races tied to the person by name, once each", () => {
    const leg = [
      { election: "2010 General", office: "State Senator", district: 15, party: "DEM", person_id: "7" },
    ] as Candidate[];
    const named = [
      { ...leg[0], person_id: "p" },
      { election: "2012 General", office: "U.S. Representative", district: 9, party: "DEM", person_id: "p" },
      { election: "2012 General", office: "U.S. Senator", district: null, party: "REP", person_id: "q" },
    ] as Candidate[];
    expect(personRaceRows("p", leg, named).map((r) => r.office)).toEqual(["State Senator", "U.S. Representative"]);
  });
});

describe("ballot measure helpers", () => {
  it("gives a share only with both counts, a kind from the measure's words, and cuts the re-read note", () => {
    expect(yesShare({ yes: 225488, no: null })).toBeNull();
    expect(yesShare({ yes: 3, no: 1 })).toBe(75);
    expect(
      measureKind({
        description: "An initiative measure proposing amendments to the constitution",
        subject: null,
        referred_by: null,
      }),
    ).toBe("An initiative amending the constitution");
    expect(measureKind({ description: "Fire districts", subject: null, referred_by: null })).toBeNull();
    // the index's own kind, from Council's memo, wins over the words
    expect(measureKind({ description: "Fire districts", subject: null, referred_by: null, kind: "initiative" })).toBe(
      "An initiative",
    );
    expect(
      measureKind({ description: "x", subject: null, referred_by: null, kind: "referendum, referred by petition" }),
    ).toBe("A referendum referred by petition");
    // where Council's memo does not list it, the printed words still say what it is (2006 Prop 202)
    expect(measureKind({ description: "An initiative measure", subject: null, referred_by: null, kind: null })).toBe(
      "An initiative",
    );
    const base = { session_slug: "s", year: 2007, number: 202, election: "2006 General", yes: 2, no: 1, passed: true };
    const m = { ...base, description: "An Initiative Measure", votes_source: "page OCR" };
    expect(voterProtected({ ...m, voter_protected: null, voter_protected_sections: 5 })).toBe(true);
    expect(voterProtected({ ...m, voter_protected: false, voter_protected_sections: 0 })).toBe(false);
    expect(voterProtected({ ...m, act: { id: 1, chapter: "PROP-202", label: "x", changes: 0 } })).toBe(true);
    expect(
      voterProtected({ ...m, election: "1996 General", act: { id: 1, chapter: "PROP-202", label: "x", changes: 0 } }),
    ).toBe(false);
    expect(actLabel({ year: 2007, chapter: "PROP-202", kind: "measure" })).toBe(
      "Proposition 202, in the 2007 Session Laws",
    );
    expect(actLabel({ year: 1941, chapter: "HCR-3", bill: "HCR3", kind: "resolution" })).toBe(
      "House Concurrent Resolution 3 (1941)",
    );
    expect(actLabel({ year: 1961, chapter: "SCR-7", bill: "SCR7", kind: "resolution", act_section: "2" })).toBe(
      "Senate Concurrent Resolution 7 (1961), § 2",
    );
    expect(actLabel({ year: 1919, chapter: "BALLOT-304-305", bill: "HB4", kind: "measure" })).toBe(
      "Ballot measure at pages 304–305 of the 1919 Session Laws (HB 4)",
    );
    expect(actLabel({ year: 1912, chapter: "MEASURE-1", bill: "HB44", kind: "measure" })).toBe(
      "Measure 1, in the 1912 Session Laws (HB 44)",
    );
    expect(actLabel({ year: 2000, chapter: "32", bill: "HB2245" })).toBe("Laws 2000, ch. 32 (HB 2245)");
    expect(actKeyLabel("HCR-3")).toBe("HCR 3");
    expect(actKeyLabel("PROP-202")).toBe("Prop. 202");
    expect(actKeyLabel("BALLOT-304-305")).toBe("pp. 304–305");
    expect(actKeyLabel("MEASURE-1")).toBe("Measure 1");
    expect(actKeyLabel("32")).toBeNull();
    expect(actKeyLabel(null)).toBeNull();
    expect(votesFrom("page OCR")).toBe("Session Laws scan");
    // the vision readers by name, and by role from the build after 2026-11-16
    expect(votesFrom("claude-fable+glm-ocr")).toBe("Re-read from the page image");
    expect(votesFrom("vision-model-3")).toBe("Re-read from the page image");
    expect(votesFrom("vision-model-1-halves+deepseek-ocr-2")).toBe("Re-read from the page image");
    const note =
      "The votes of 1914 Prop 100, 1998 General Prop 201 were read from the page images by vision models, which the page OCR could not read: two independent readers gave the same figures (votes_source names them), but check them against the page before relying on them. For 1914 Prop 100 they corrected a figure the page OCR misread, and the county figures they read add up to it.";
    const shown = [{ election: "1998 General", year: 1999, number: 201 }];
    expect(scopeRereadNote(note, shown)).toBe(
      "The votes of 1998 General Proposition 201 were read from the page images by vision models, which the page OCR could not read: two independent readers gave the same figures (each row's source names them), but check them against the page before relying on them.",
    );
    expect(scopeRereadNote(note, [{ election: "2024 General", year: 2025, number: 133 }])).toBeNull();
    expect(electionYear({ election: null, year: 1977 })).toBe(1977);
  });
});

describe("compilations vitals", () => {
  it("counts whole and thin years by the heat-map's shares, and gives the newest year's share", () => {
    const comps = [
      { year: 2002, archived: 99, listed: 100 },
      { year: 2003, archived: 96, listed: 100 },
      { year: 2010, archived: 5, listed: 100 },
      { year: 2026, archived: 78, listed: 100 },
    ];
    const shares = new Map(comps.map((c) => [c.year, { archived: c.archived, denom: c.listed }]));
    const v = compVitals(comps, shares, [{ title: 24 }, { title: 2 }]);
    expect(v.map((x) => [x.label, x.value, x.note])).toEqual([
      ["Years held", "4", "2002–2003, 2010 and 2026"],
      ["95% or more", "2", "years: 2002–2003"],
      ["Under 10%", "1", "years: 2010"],
      ["Newest, 2026", "78%", "78 of 100 sections listed"],
      ["In no compilation", "2", "titles 2 and 24"],
    ]);
  });
});

describe("compilations words", () => {
  it("states the shape, names sources, and picks a title's usual name", () => {
    expect(yearRuns([2003, 1999, 2000, 2001, 2024])).toBe("1999–2001, 2003 and 2024");
    const shares = new Map([
      [1999, { archived: 99, denom: 100 }],
      [2000, { archived: 100, denom: 100 }],
      [2010, { archived: 5, denom: 100 }],
      [2015, { archived: 50, denom: 100 }],
    ]);
    expect(shapeWords(shares)).toBe(
      "Whole compilations (95% or more of the sections) are held for 1999–2000; 1 year holds under 10% of the sections (2010).",
    );
    expect(sourceWords("live,wayback")).toBe("azleg.gov and the Wayback Machine");
    expect(sourceWords("wayback")).toBe("The Wayback Machine");
    const comps = [2001, 2002, 2024].map((y, i) => ({
      year: y,
      titles_detail: [
        { title: 1, title_name: i === 2 ? "General Provision" : "General Provisions", archived: 1, listed: 1 },
        { title: 8, title_name: y >= 2024 ? "Child Safety" : "Children", archived: 1, listed: 1 },
      ],
    }));
    // a cut-short name is the full one; a renamed title's name follows the year shown, newest without one
    expect(titleNames(comps).get(1)).toBe("General Provisions");
    expect(titleNames(comps).get(8)).toBe("Child Safety");
    const runs = titleNameRuns(comps);
    expect(runs["1"]).toEqual([{ from: 2001, name: "General Provisions" }]);
    expect(runs["8"]).toEqual([
      { from: 2001, name: "Children" },
      { from: 2024, name: "Child Safety" },
    ]);
    expect(titleNameIn(runs, 8, 2010)).toBe("Children");
    expect(titleNameIn(runs, 8, 1998)).toBe("Children");
    expect(titleNameIn(runs, 8, "2024")).toBe("Child Safety");
    expect(titleNameIn(runs, 8)).toBe("Child Safety");
    expect(titleNameIn(runs, 99)).toBeNull();
  });
});

describe("pipeline words", () => {
  it("says ps's elapsed time, a round tick step, and the all-quiet line", () => {
    expect(elapsedWords("01-12:40:21")).toBe("1 day 12 h");
    expect(elapsedWords("03:05:00")).toBe("3 h 5 min");
    expect(elapsedWords("12:30")).toBe("12 min");
    expect(niceStep(80)).toBe(100);
    expect(niceStep(33)).toBe(50);
    const now = Date.parse("2026-11-07T21:00:00Z");
    const s = {
      crawls: { ars_live: { running: true, log: { progress_at: "2026-11-07T20:57:00Z" } } },
      builds: { index_built_at: "2026-11-07T20:00:00Z" },
      ocr: { volumes: 10, volumes_complete: 10, not_split: ["253054"] },
    };
    expect(quietWords(s, now)).toBe(
      "All quiet: the full crawl of azleg.gov moved 3 min ago; the index was built 1 h ago; OCR is complete; 1 read volume is not split.",
    );
    expect(pipelineFinding({ ...s, alerts: [] }, now)).toBe(quietWords(s, now));
    expect(pipelineFinding({ alerts: [{ level: "warning" }, { level: "error" }] }, now)).toBe(
      "2 things need attention, 1 of them a problem.",
    );
    expect(pipelineFinding({ alerts: [{ level: "error" }] }, now)).toBe("One thing needs attention, a problem.");
    const v = pipelineVitals(
      {
        ...s,
        crawls: { ...s.crawls, ars_wayback: { running: false } },
        ocr: { ...s.ocr, pages: 20, pages_cached: 18 },
        builds: { ...s.builds, probes: [{ at: "2026-10-27T21:40:00", total: { gaps: 14, dups: 95 } }] },
        processes: { spiders: [{}], watchers: [] },
      },
      now,
    );
    expect(v.map((x) => [x.label, x.value, x.note])).toEqual([
      ["Crawls running", "1 of 2", "Full crawl of azleg.gov"],
      ["OCR volumes read", "10 of 10", "18 of 20 pages"],
      ["Index built", "1 h ago", "Nov 7, 2026"],
      ["Newest probe", "14 gaps", "95 duplicates; Oct 27, 2026"],
      ["Also running", "1", "spiders and watchers"],
    ]);
  });
});

describe("committee seats", () => {
  it("reads a roster's dates and joins a seat two rosters list", () => {
    expect(rosterDate("the session's start; the rest 2015-09-14 to 2016-07-20")).toBe(
      "the session's start; the rest Sep 14, 2015 to Jul 20, 2016",
    );
    const seat = { session_slug: "s", year: 2009, chamber: "house", committee: "Ways and Means", role: "vice chair" };
    const rows = seatRows([
      { ...seat, as_of: "2009-08-01" },
      { ...seat, as_of: "2016-07-06" },
      { ...seat, role: "member", as_of: "2009-08-01" },
    ]);
    expect(seatSession({ year: 2009, session_slug: "49th-legislature-3rd-special-session" })).toBe("2009, 3rd special");
    expect(seatSession({ year: 2009, session_slug: "49th-legislature-1st-regular-session" })).toBe("2009");
    expect(rows.map((r) => r.dates)).toEqual([["Aug 1, 2009", "Jul 6, 2016"], ["Aug 1, 2009"]]);
  });
});

describe("termChangeWords", () => {
  it("says a term was left or joined, with the successor and the note", () => {
    expect(termChangeWords({ name: "Jane Dee Hull" })).toBeNull();
    expect(
      termChangeWords({
        name: "Jane Dee Hull",
        partial_term: { left_mid_term: true, note: "not on the legislature's later rosters" },
      }),
    ).toBe("Left during the term (not on the legislature's later rosters).");
    expect(
      termChangeWords({
        name: "Jerry Lewis",
        partial_term: { joined_mid_term: true, replaced: "Russell Pearce", note: "Sworn in 11/22/2011" },
      }),
    ).toBe("Joined during the term, succeeding Russell Pearce (sworn in 11/22/2011).");
    expect(
      termChangeWords({
        name: "Debbie Lesko",
        partial_term: {
          left_mid_term: true,
          replaced_by: "Rick Gray",
          note: "Resigned Jan. 8, 2018; Debbie Lesko resigned from the Senate on January 8, 2018",
        },
      }),
    ).toBe("Left during the term, succeeded by Rick Gray (resigned Jan. 8, 2018).");
    expect(
      termChangeWords({
        name: "Russell Pearce",
        partial_term: {
          left_mid_term: true,
          replaced_by: "Jerry Lewis",
          note: "recalled; Jerry Lewis elected at the 2011 Recall election",
        },
      }),
    ).toBe("Left during the term (recalled; Jerry Lewis elected at the 2011 Recall election).");
    expect(termChangeWords({ partial_term: { left_mid_term: true, replaced_by: "Ann Smith" } })).toBe(
      "Left during the term, succeeded by Ann Smith.",
    );
  });
});

describe("changeNote", () => {
  it("puts what happened first, its dates in words, and where the row comes from short after it", async () => {
    const { changeNote } = await import("../src/routes/Person.tsx");
    expect(
      changeNote(
        "not on the session's printed roster: added from the record of the change (the State Library's page); party from the State Library's page; resigned 2007-07-24; succeeded by Thomas \"Tom\" Chabin, seated 2007-09-10",
      ),
    ).toBe(
      'resigned Jul 24, 2007; succeeded by Thomas "Tom" Chabin, seated Sep 10, 2007; not on the printed roster, added with the party from the State Library\'s page',
    );
    // a party from the page on a row the roster prints stays its own clause
    expect(changeNote("party from the State Library's page; died 1931-02-01")).toBe(
      "died Feb 1, 1931; party from the State Library's page",
    );
  });
});

describe("leavingOnly", () => {
  it("keeps what a note says of the leaving, not of the joining", async () => {
    const { leavingOnly } = await import("../src/routes/Person.tsx");
    expect(leavingOnly("appointed to succeed Andrew Nichols (died); seated 2001-04-26")).toBe("");
    expect(leavingOnly("appointed to succeed Ann Smith (resigned); seated 2001-04-26; resigned 2002-01-10")).toBe(
      "resigned 2002-01-10",
    );
  });
});

describe("careerWords", () => {
  const p = { name: "Jane Dee Hull", first_year: 1979, last_year: 1993 };
  it("names leadership by legislature, how the last term ended, and later offices", () => {
    const { career, chairs } = careerWords(
      p,
      [
        { legislature: 38, chamber: "house", roles: [{ role: "Majority Whip" }] },
        { legislature: 39, chamber: "house", roles: [{ role: "Speaker" }] },
        { legislature: 40, chamber: "house", roles: [{ role: "Speaker" }] },
        {
          legislature: 41,
          chamber: "house",
          partial_term: { left_mid_term: true, note: "not on the legislature's later rosters" },
        },
      ],
      [
        { label: "Secretary of State", first: 1995, last: 1997 },
        { label: "Governor", first: 1998, last: 2002 },
      ],
      [],
    );
    expect(career).toEqual([
      "House Majority Whip in the 38th Legislature; Speaker of the House in the 39th and 40th Legislatures.",
      "Left the House during the 41st Legislature (not on the legislature's later rosters).",
      "Later listed as Secretary of State 1995–1997 and Governor 1998–2002.",
    ]);
    expect(chairs).toBeNull();
  });
  it("splits a printed role and drops its note; chairs newest first, four named", () => {
    const { career, chairs } = careerWords(
      { first_year: 2019, last_year: 2024 },
      [
        {
          legislature: 56,
          chamber: "house",
          roles: [{ role: "Minority Leader (Effective 3/2/2023); Assistant Minority Leader" }],
        },
      ],
      [],
      [
        { year: 2019, committee: "Rules", role: "chair" },
        { year: 2020, committee: "Rules", role: "chair" },
        { year: 2021, committee: "Ways and Means", role: "chair" },
        { year: 2022, committee: "Health", role: "chair" },
        { year: 2023, committee: "Education", role: "chair" },
        { year: 2024, committee: "Water", role: "chair" },
        { year: 2024, committee: "Elections", role: "member" },
      ],
    );
    expect(career).toEqual([
      "House Minority Leader in the 56th Legislature; House Assistant Minority Leader in the 56th Legislature.",
    ]);
    expect(chairs).toBe("Chaired Water (2024), Education (2023), Health (2022), Ways and Means (2021) and 1 more.");
  });
  it("legislatureRuns", () => {
    expect(legislatureRuns([45, 46, 47, 50])).toBe("45th–47th and 50th Legislatures");
  });
});

describe("absentWords", () => {
  it("says which sections a person's page leaves out", () => {
    const all = { sponsors: true, votes: true };
    expect(absentWords(3, all)).toBeNull();
    expect(absentWords(0, all)).toBe("The index holds no committee seats for this person.");
    expect(absentWords(0, heldFor([40, 41]))).toBe(
      "The index holds no committee seats, sponsors or floor votes for this person (sponsors are held from 1997; floor votes for 1997 to 2002 and from 2007).",
    );
    // a member of 2003-2006 alone: sponsors, but no roll calls
    expect(heldFor([46, 47])).toEqual({ sponsors: true, votes: false });
    expect(absentWords(2, heldFor([46]))).toBe(
      "The index holds no floor votes for this person (floor votes for 1997 to 2002 and from 2007).",
    );
    expect(heldFor([44])).toEqual({ sponsors: true, votes: true });
  });
});

describe("seatConflict", () => {
  const seats = [{ legislature: 51, chamber: "house", district: 21 }];
  const race = {
    winner: false,
    race_winner_marked: true,
    office: "State Representative",
    district: 21,
    election_year: 2012,
  };
  it("finds a lost race for the seat the person then held", () => {
    expect(seatConflict(race, seats)).toEqual(seats[0]);
  });
  it("leaves a win, an unmarked race, another district or an odd-year election alone", () => {
    expect(seatConflict({ ...race, winner: true }, seats)).toBeNull();
    expect(seatConflict({ ...race, race_winner_marked: false }, seats)).toBeNull();
    expect(seatConflict({ ...race, district: 9 }, seats)).toBeNull();
    expect(seatConflict({ ...race, election_year: 2011 }, seats)).toBeNull();
    expect(seatConflict({ ...race, office: "State Senator" }, seats)).toBeNull();
  });
});

const seat = (committee: string, as_of: string) => ({
  session_slug: "55th-legislature-2nd-regular-session",
  year: 2022,
  chamber: "house",
  committee,
  role: "member",
  as_of,
});

describe("seatGroups", () => {
  it("groups a person's seats by session, latest first, chairs first, a shared roster date once", () => {
    const g = seatGroups([
      {
        session_slug: "49th-legislature-1st-regular-session",
        year: 2009,
        chamber: "house",
        committee: "Rules",
        role: "member",
        as_of: "2009-01-12",
      },
      {
        session_slug: "53rd-legislature-1st-regular-session",
        year: 2017,
        chamber: "senate",
        committee: "Rules",
        role: "member",
        as_of: "2017-01-09",
      },
      {
        session_slug: "53rd-legislature-1st-regular-session",
        year: 2017,
        chamber: "senate",
        committee: "Appropriations",
        role: "chair",
        as_of: "2017-01-09",
      },
      {
        session_slug: "49th-legislature-1st-regular-session",
        year: 2009,
        chamber: "house",
        committee: "Water",
        role: "member",
        as_of: "2009-03-01",
      },
    ]);
    expect(g.map((x) => x.first.year)).toEqual([2017, 2009]);
    expect(g[0].rows.map((r) => r.committee)).toEqual(["Appropriations", "Rules"]);
    expect(g[0].shared).toBe("Jan 9, 2017");
    expect(g[1].shared).toBeNull();
    expect(rosterLabel("Jan 9, 2017")).toBe("Roster dated Jan 9, 2017");
    expect(rosterLabel("the session's start")).toBe("Roster: the session's start");
  });
  it("puts the roster most of a session's seats share in the heading, and a subcommittee's own under its seat", () => {
    const [g] = seatGroups([
      seat("Appropriations", "2022-01-14"),
      seat("Government & Elections", "2022-01-14"),
      seat("Military Affairs & Public Safety", "2022-01-14"),
      seat("Appropriations Subcommittee on Government", "2024-08-04"),
    ]);
    expect(g.shared).toBe("Jan 14, 2022");
    const odd = g.rows.find((r) => r.committee.startsWith("Appropriations Sub"))!;
    expect(odd.dates.join("; ")).toBe("Aug 4, 2024");
  });
});

const divisionRow = (division: string | null, name: string) => ({ line: { division, name } });
const line = (acts: Partial<ActLink>[]) => ({ acts, fiscal_year: 2023, figures: {} }) as Line;

describe("appropriations", () => {
  it("recases the report's names, keeping acronyms", () => {
    expect(reportName("ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM")).toBe(
      "Arizona Health Care Cost Containment System",
    );
    expect(reportName("BHS SECURE BEHAVIORAL HEALTH RESIDENTIAL FACILITIES")).toBe(
      "BHS Secure Behavioral Health Residential Facilities",
    );
    expect(reportName("EPD ARPA")).toBe("EPD ARPA");
    expect(reportName("U OF A MAIN CAMPUS")).toBe("U of A Main Campus");
    expect(reportName("DES TITLE XIX PASS THROUGH")).toBe("DES Title XIX Pass Through");
    expect(reportName("ADOA DATA CENTER")).toBe("ADOA Data Center");
    expect(reportName("KIDSCARE ADMINISTRATION")).toBe("KidsCare Administration");
    expect(agencyName("")).toBe("No agency heading on the report's page");
    expect(reportName("DEPARTMENT OF A KIND")).toBe("Department of A Kind");
    expect(reportName("DEPARTMENT OF STATE - SECRETARY OF STATE")).toBe("Department of State - Secretary of State");
    expect(reportName("Already Mixed")).toBe("Already Mixed");
  });
  it("keeps an act's own session's links and sums its amounts", () => {
    const rows = actLines(
      [
        line([{ session_slug: "a", amount: 100, confidence: "high" }]),
        line([{ session_slug: "b", amount: 50, confidence: "high" }]),
        line([
          { session_slug: "a", amount: 10, confidence: "high" },
          { session_slug: "a", amount: 5, confidence: "medium" },
        ]),
      ],
      "a",
    );
    expect(rows.map((r) => r.amount)).toEqual([100, 15]);
  });
  it("keeps an agency's divisions together, in the order they first appear", () => {
    expect(
      byDivision([divisionRow("A", "1"), divisionRow("B", "2"), divisionRow("A", "3"), divisionRow(null, "4")]).map(
        (x) => x.line.name,
      ),
    ).toEqual(["1", "3", "2", "4"]);
  });
  it("says a fiscal year and an inferred tie in words", () => {
    expect(fiscalYearWords(2023)).toBe("fiscal 2023 (July 2022 to June 2023)");
    expect(bigDollars(5_812_000_000)).toBe("$5.8 billion");
    expect(linkWords({ unit: "6", confidence: "high", basis: "amount and agency in the section" })).toBe(
      "Section 6 of this act prints this amount and names the agency.",
    );
    expect(linkWords({ unit: "31", confidence: "medium", basis: null })).toMatch(
      /inferred: two or more sections of the session print it so/,
    );
  });
});

describe("failureWords", () => {
  it("says why a request failed in a reader's terms", () => {
    expect(failureWords(new ApiError("Failed to fetch", 0))).toMatch(/did not answer/);
    expect(failureWords(new ApiError("unknown tool", 400))).toMatch(/could not answer this question/);
    expect(failureWords(new ApiError("child died", 502))).toMatch(/could not reach the index/);
    expect(failureWords(new ApiError("Error executing tool get_act: database is locked", 503))).toMatch(
      /index could not be read just now/,
    );
    expect(failureWords(new ApiError("too many calls are waiting for the index", 503))).toMatch(
      /many requests just now/,
    );
    // a missing index is no rebuild to wait out: it has to be fetched or built
    const missing = failureWords(
      new ApiError(
        "index not found at dist/azlex.sqlite. Download it with `azlex-mcp fetch-data` (or `uvx azlex-mcp fetch-data`), or point --db or AZLEX_DB at an index you have",
        503,
      ),
    );
    expect(missing).toMatch(/No index is in place/);
    expect(missing).not.toMatch(/rebuild|damaged/);
    expect(failureWords(new Error("odd"))).toMatch(/Something went wrong/);
  });
});

const afrLine = (name: string, agency: string, net: number, expended: number, division: string | null = null) =>
  fixture<Line>({
    name,
    agency,
    division,
    statement: "GENERAL FUND",
    figures: { general: net, capital: 0, net, expended, lapsed: net - expended, carry_out: 0 } as Figures,
    acts: [],
  });
const keyed = (agency: string, agency_key: string, name = "X") => fixture<Line>({ agency, agency_key, name });
/** A line as one year's report prints it: its agency's name and key, the line's name and what was available. */
const printedLine = (agency: string, agency_key: string, name: string, net: number) =>
  ({ agency, agency_key, name, figures: { net } }) as NamedLine;
/** A line's tie to an act section: the chapter, the bill, the amount its section prints. */
const tie = (chapter: string, bill: string, amount: number, unit = "1") =>
  ({ year: 2023, session_slug: "56th-1r", chapter, bill, unit, amount, confidence: "high" }) as ActLink;
/** A report line tied to the acts given. */
const tied = (acts: ActLink[]) => ({ ...afrLine("X", "AGENCY", 1, 1), acts }) as Line;
/** The agencies' names, in order. */
const names = (xs: { agency: string }[]) => xs.map((x) => x.agency);
/** A line of an agency under a key, appropriated `general` with a supplemental. */
const keyedLine = (agency: string, key: string, general: number, supplemental = 0) =>
  ({
    ...afrLine("X", agency, general, general),
    agency_key: key,
    figures: { general, capital: 0, supplemental, net: general, expended: general, lapsed: 0, carry_out: 0 },
  }) as Line;

describe("the appropriations page", () => {
  const lines = [
    afrLine("SCHOOL AID", "DEPARTMENT OF EDUCATION", 100, 90, "FORMULA PROGRAMS"),
    afrLine("PRISONS", "CORRECTIONS", 50, 50),
  ];
  it("finds lines by the words of their name, agency or division", () => {
    expect(matchLines(lines, "formula").map((x) => x.name)).toEqual(["SCHOOL AID"]);
    expect(matchLines(lines, "corrections prisons").length).toBe(1);
    expect(matchLines(lines, "").length).toBe(2);
  });
  it("finds the agencies a search names, for their pages across the years", () => {
    expect(
      matchedAgencies(
        [
          keyed("DEPARTMENT OF CORRECTIONS", "DCA"),
          keyed("DEPARTMENT OF CORRECTIONS", "DCA", "Y"),
          keyed("DEPARTMENT OF JUVENILE CORRECTIONS", "DJA"),
          keyed("LOTTERY", "LOA", "CORRECTIONS FEE"),
        ],
        "corrections",
      ),
    ).toEqual([
      { key: "DCA", name: "DEPARTMENT OF CORRECTIONS" },
      { key: "DJA", name: "DEPARTMENT OF JUVENILE CORRECTIONS" },
    ]);
  });
  it("says a search that matches nothing, not a finding of $0", () => {
    expect(noMatchWords(2010, "zzz")).toBe(
      "No line or agency in fiscal 2010 (July 2009 to June 2010) matches \u201czzz\u201d. Try fewer words, part of a name, or another year.",
    );
  });
  it("says the years not held, by why", () => {
    expect(
      notHeldWords([
        { fiscal_year: 2025, why: "not captured" },
        { fiscal_year: 2020, why: "the Wayback capture is cut at 1 MiB" },
        { fiscal_year: 2022, why: "the Wayback capture is cut at 1 MiB" },
      ]),
    ).toBe("Not held: fiscal 2020 and 2022 (the archived copy is cut off) and 2025 (never archived).");
  });
  it("names a line's statement, division and fund", () => {
    expect(lineGroup(lines[0])).toBe("General Fund: Formula Programs");
    expect(lineGroup(lines[1])).toBe("General Fund");
    expect(lineGroup({ statement: "OTHER FUNDS", fund: "2152 INFORMATION TECHNOLOGY FUND" })).toBe(
      "Other Funds: Information Technology Fund (fund 2152)",
    );
    expect(lineGroup({ statement: "OTHER FUNDS", fund: "2088" })).toBe("Other Funds: fund 2088");
    expect(lineGroup({ statement: "OTHER FUNDS", fund: "2088" }, false)).toBe("Other Funds");
    expect(fundWords("2030 STATE HIGHWAY FUND")).toBe("State Highway Fund (fund 2030)");
    expect(fundWords(null)).toBeNull();
  });
  it("names the General Fund's part where the lines run beyond it, unless the General Fund alone is shown", () => {
    const other = { ...afrLine("TRUST", "LOTTERY", 30, 10), statement: "OTHER FUNDS" };
    expect(yearDetail([...lines, other])).toMatch(
      /The General Fund's part: \$150 appropriated, \$150 available, \$140 expended\./,
    );
    expect(yearDetail(lines, "general")).not.toContain("General Fund's part");
    expect(yearWords(2023, lines, "", "general")).toContain("the report lists 2 General Fund lines across 2 agencies");
  });
  it("says the year's finding in one sentence, the rest of the chain under it", () => {
    expect(yearWords(2023, lines, "")).toBe(
      "In fiscal 2023 (July 2022 to June 2023), the report lists 2 lines across 2 agencies: $150 appropriated; $140 expended, 93% of the $150 available.",
    );
    expect(yearDetail(lines)).toBe(
      "Available adds money carried in, supplementals and other adjustments to that; $10 reverted and $0 was carried forward. None of the lines is tied to an act.",
    );
  });
  it("never totals a year cut at the tool's limit as the year", () => {
    expect(yearWords(2023, lines, "", "all", true)).toMatch(
      /\$140 expended, 93% of the \$150 available\. The year has more lines than the index returns at once, so these are the totals of the lines shown, not the year's\.$/,
    );
  });
  it("keeps supplementals beside what was appropriated, a reduction with its sign in words, not as $-", () => {
    const sup = {
      ...lines[0],
      figures: { ...lines[0].figures, supplemental: 25, net: (lines[0].figures.net ?? 0) + 25 },
    };
    expect(yearWords(2023, [sup, lines[1]], "")).toContain("$150 appropriated and $25 in supplementals; $140 expended");
    expect(yearDetail([sup, lines[1]])).toContain("money carried in and other adjustments");
    const cut = { ...sup, figures: { ...sup.figures, supplemental: -2_500_000 } };
    expect(yearWords(2023, [cut, lines[1]], "")).toContain(
      "$150 appropriated less $2.5 million in supplemental reductions; $140 expended",
    );
    expect(yearWords(2023, [cut, lines[1]], "")).not.toContain("$-");
  });
  it("counts the lines an earlier budget year appropriated", () => {
    const carried = { ...lines[0], fiscal_year: 2023, bfy: 2021 };
    expect(yearDetail([carried, { ...lines[1], fiscal_year: 2023, bfy: 2023 }])).toContain(
      "was carried forward. 1 of the lines is an earlier fiscal year's appropriation still being spent.",
    );
    expect(yearDetail([carried, carried])).toContain("2 of the lines are earlier fiscal years' appropriations still");
    expect(yearDetail(lines)).not.toContain("still being spent");
  });
  it("says the year against the year before, appropriated with supplementals", async () => {
    const { signedShort } = await import("../src/components/Appropriations.tsx");
    const { pctOf } = await import("../src/components/YearChange.tsx");
    const sup = { ...lines[0], figures: { ...lines[0].figures, supplemental: 50 } };
    expect(againstPriorWords(2023, [sup, lines[1]], lines)).toBe(
      "Against fiscal 2022's report, that is up $50 (33%), appropriated with supplementals.",
    );
    expect(againstPriorWords(2023, lines, lines)).toBe(
      "Against fiscal 2022's report, that is the same, appropriated with supplementals.",
    );
    expect(againstPriorWords(2023, lines, [])).toBe("Fiscal 2022's report lists no such line.");
    expect(signedShort(958_300_000)).toBe("+$958.3M");
    expect(signedShort(-3_500_000)).toBe("−$3.5M");
    expect(pctOf(100, 104.8)).toBe("up 4.8%");
    expect(pctOf(100, 100)).toBe("unchanged");
  });
  it("orders the agencies by size, by change or by name", () => {
    const a = { agency: "AHCCCS", approp: 900, net: 900, change: 50 };
    const b = { agency: "CORRECTIONS", approp: 500, net: 500, change: -80 };
    const c = { agency: "ARTS", approp: 10, net: 10, change: null };
    const d = { agency: "DEPARTMENT OF EDUCATION", approp: 700, net: 700, change: 120 };
    expect(names(orderAgencies([c, b, d, a], "approp"))).toEqual([
      "AHCCCS",
      "DEPARTMENT OF EDUCATION",
      "CORRECTIONS",
      "ARTS",
    ]);
    // the rises first, the largest leading; then the cuts; an agency without a year before last
    expect(names(orderAgencies([c, b, d, a], "up"))).toEqual([
      "DEPARTMENT OF EDUCATION",
      "AHCCCS",
      "CORRECTIONS",
      "ARTS",
    ]);
    expect(names(orderAgencies([c, b, d, a], "down"))).toEqual([
      "CORRECTIONS",
      "AHCCCS",
      "DEPARTMENT OF EDUCATION",
      "ARTS",
    ]);
    expect(names(orderAgencies([c, b, d, a], "name"))).toEqual([
      "AHCCCS",
      "ARTS",
      "CORRECTIONS",
      "DEPARTMENT OF EDUCATION",
    ]);
    expect(orderWords("approp", 2024)).toBe("By agency, the largest appropriated first");
    expect(orderWords("up", 2024)).toBe(
      "By agency, the largest increase from fiscal 2024 first and the cuts after them; an agency not in that report comes last",
    );
    expect(orderWords("down", null)).toBe("By agency, the largest appropriated first");
    expect(orderWords("name", null)).toBe("By agency, by name");
  });
  it("matches an agency across the years by all its keys, and counts a key printed under two names once", () => {
    // the Department of Administration is printed under two keys, both years
    const now = [
      keyedLine("DEPARTMENT OF ADMINISTRATION", "ADA", 300),
      keyedLine("DEPARTMENT OF ADMINISTRATION", "AAA", 100, 10),
    ];
    const before = [
      keyedLine("DEPARTMENT OF ADMINISTRATION", "ADA", 250),
      keyedLine("DEPARTMENT OF ADMINISTRATION", "AAA", 150),
    ];
    const [adoa] = agencyRows(now, before);
    expect(adoa.change).toBe(10);
    expect(adoa.before).toBe(400);
    expect(adoa.withNames).toEqual([]);
    // one key under two names this year, one name the year before: the larger row counts both
    const split = [
      keyedLine("DEPARTMENT OF CORRECTIONS", "DCA", 900),
      keyedLine("STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION", "DCA", 40),
    ];
    const merged = [keyedLine("DEPARTMENT OF CORRECTIONS", "DCA", 1000)];
    const [doc, fund] = agencyRows(split, merged);
    expect(doc.change).toBe(-60);
    expect(doc.withNames).toEqual(["STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION"]);
    expect(fund.change).toBeNull();
    expect(fund.countedWith).toBe("DEPARTMENT OF CORRECTIONS");
    // no year before held: no change on any row; a key the year before lacks: null change, no countedWith
    expect(agencyRows(split, null).map((r) => [r.change, r.countedWith])).toEqual([
      [null, null],
      [null, null],
    ]);
    expect(agencyRows([keyedLine("NEW BOARD", "NBA", 5)], merged)[0]).toMatchObject({
      change: null,
      before: null,
      countedWith: null,
    });
  });
  it("says when a key prints under two names, or a name under two keys", () => {
    const dca = [
      printedLine("DEPARTMENT OF CORRECTIONS", "DCA", "LUMP SUM", 900),
      printedLine("STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION", "DCA", "EDUCATION", 40),
      printedLine("DEPARTMENT OF CORRECTIONS", "DCA", "CAPITAL", 10),
    ];
    const printed = namesPrinted(dca);
    expect(printed).toEqual([
      { name: "DEPARTMENT OF CORRECTIONS", lines: 2 },
      { name: "STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION", lines: 1 },
    ]);
    expect(namesWords(printed, 2025)).toBe(
      "Fiscal 2025's report prints these lines under two names: Department of Corrections (2 lines) and State Education Fund for Correctional Education (1 line). Both are counted here.",
    );
    const adoa = [
      printedLine("DEPARTMENT OF ADMINISTRATION", "ADA", "LUMP SUM", 300),
      printedLine("DEPARTMENT OF ADMINISTRATION", "AAA", "EQUALIZATION AID - COCHISE", 5),
      printedLine("DEPARTMENT OF ADMINISTRATION", "AAA", "OPERATING STATE AID - MARICOPA", 50),
      printedLine("DEPARTMENT OF ADMINISTRATION DIVISION", "XXA", "OTHER", 1),
    ];
    const others = otherKeysPrinted(adoa, "DEPARTMENT OF ADMINISTRATION", "ADA");
    expect(others).toEqual([{ key: "AAA", lines: 2, largest: "OPERATING STATE AID - MARICOPA", net: 50 }]);
    expect(otherKeyWords("Department of Administration", others[0], 2025)).toBe(
      "The report prints a second Department of Administration under another key, with 2 lines in fiscal 2025, the largest Operating State Aid - Maricopa; it is not counted here.",
    );
    expect(otherKeysPrinted(adoa, "DEPARTMENT OF ADMINISTRATION", "AAA")[0].key).toBe("ADA");
  });
  it("names a session's budget acts from the lines tied to them", () => {
    const acts = budgetActs(
      [
        tied([tie("133", "SB1720", 100), tie("133", "SB1720", 50, "2")]),
        tied([tie("135", "SB1722", 500)]),
        tied([tie("133", "SB1720", 25)]),
        tied([{ ...tie("9", "HB1", 9999), session_slug: "55th-1r" }]),
      ],
      "56th-1r",
    );
    expect(acts.map((a) => [a.chapter, a.lines, a.amount])).toEqual([
      ["135", 1, 500],
      ["133", 2, 175],
    ]);
    expect(budgetActWords(acts[1])).toBe(
      "2 of the Annual Financial Report's lines are tied to it, $175 between them; not the act's total",
    );
    expect(budgetActWords(acts[0])).toBe(
      "1 of the Annual Financial Report's lines is tied to it, $500 on that line; not the act's total",
    );
  });
  it("puts a minus before the dollar sign", () => {
    expect(bigDollars(-112_500_000)).toBe("−$112.5 million");
    expect(shortDollars(-1_200_000_000)).toBe("−$1.2B");
    expect(bigDollars(112_500_000)).toBe("$112.5 million");
  });
  it("finds lines by their fund too", () => {
    const other = { ...afrLine("TRUST", "LOTTERY", 30, 10), statement: "OTHER FUNDS" };
    expect(matchLines([...lines, other], "other funds")).toEqual([other]);
    expect(matchLines([...lines, other], "general fund")).toEqual(lines);
  });
  it("names the act in a link's note", () => {
    expect(linkNote({ year: 2022, chapter: "313", unit: "31", confidence: "high", basis: null } as ActLink)).toBe(
      "Laws 2022, ch. 313, sec. 31 prints this amount and names the agency.",
    );
  });
});

describe("the index's refreshes since its build", () => {
  const refreshed = [
    {
      parts: ["appropriations", "executive_budget"],
      at: "2026-11-09T12:57:40Z",
      stats: { executive_budget: { figures: 2 } },
    },
    { parts: ["executive_budget"], at: "2026-11-09T12:59:29Z", stats: { executive_budget: { figures: 3 } } },
  ];
  it("names each part once and takes the latest refresh's counts", () => {
    expect(refreshedParts(refreshed)).toBe("the Annual Financial Report's appropriations and the Executive Budget");
    expect(refreshedParts([])).toBeNull();
    expect(
      refreshedParts([
        { at: "2026-11-11T02:11:26+00:00", parts: ["bill_amendments"] },
        { at: "2026-11-11T02:46:15+00:00", parts: ["fiscal_notes"] },
      ] as Parameters<typeof refreshedParts>[0]),
    ).toBe("amendments and JLBC's fiscal notes");
    const s = currentStats({ executive_budget: { figures: 1 }, appropriations: { lines: 5 }, refreshed });
    expect(s.executive_budget.figures).toBe(3);
    expect(s.appropriations.lines).toBe(5); // a part refreshed without stats keeps the build's
  });
});

describe("appropriationsWords", () => {
  it("says the money held in a sentence", () => {
    expect(
      appropriationsWords(
        [
          { fiscal_year: 2002, lines: 100, checked: 99, linked: 30 },
          { fiscal_year: 2023, lines: 100, checked: 100, linked: 50 },
        ],
        [{ fiscal_year: 2022 }],
      ),
    ).toBe(
      "2 fiscal years of the State's Annual Financial Report, 2002 to 2023: 200 appropriation lines, all but 1 adding up as the report's own totals require, and 40% tied to the act that made them. One year is not held.",
    );
    expect(appropriationsWords([], [])).toBeNull();
  });
});

describe("candidate filings", () => {
  it("reads the lists' dates", () => {
    expect(filingDate("06/29/2006")).toBe("Jun 29, 2006");
    expect(filingDate("5/8/2014")).toBe("May 8, 2014");
    expect(filingDate("")).toBeNull();
    expect(filingDate("sometime")).toBe("sometime");
  });
  it("does not call a write-in a party", () => {
    expect(partyOf({ party: "Write-In" })).toBe("No party");
    expect(partyOf({ party: "Democratic" })).toBe("Democratic");
  });
  it("gives one word for a party however the list spells it, where the index codes it", () => {
    expect(partyOf({ party: "None", party_code: "NONE", year: 2018 })).toBe("No party");
    expect(partyOf({ party: "No Party", party_code: "NONE", year: 2018 })).toBe("No party");
    expect(partyOf({ party: "Arizona Independent Party", party_code: "NOL", year: 2026 })).toBe("Arizona Independent");
    expect(partyOf({ party: "No Labels", party_code: "NOL", year: 2024 })).toBe("No Labels");
    // a code the app has no name for, or none read (today's index): as the list prints it
    expect(partyOf({ party: "ACN", party_code: "ACN", year: 2014 })).toBe("ACN");
    expect(partyOf({ party: "Constitution", party_code: null, year: 2010 })).toBe("Constitution");
    expect(partyOf({ party: "Write-In", party_code: null, year: 2010 })).toBe("No party");
  });
  it("says what became of a filing", () => {
    expect(filingStatus({ status: "withdrawn", status_date: "06/29/2006", kind: "nomination" })).toBe(
      "Withdrew, Jun 29, 2006",
    );
    expect(filingStatus({ status: "removed", status_date: "06/17/2014", kind: "nomination" })).toBe(
      "Removed from the ballot, Jun 17, 2014",
    );
    expect(filingStatus({ status: "active", status_date: null, kind: "write-in" })).toBe("Filed as a write-in");
    expect(filingStatus({ status: "withdrawn late", status_date: null, kind: "nomination" })).toMatch(
      /after the deadline \(the name stayed on the ballot\)/,
    );
  });
});

const actRow = (amount: number, net: number, expended: number) =>
  ({
    amount,
    links: [],
    line: { figures: { net, expended, lapsed: net - expended, carry_out: 0 } } as Line,
  }) as Parameters<typeof actMoneyWords>[1][number];

describe("an act's money in the budget's terms", () => {
  it("says when the lines had less available than the act printed", () => {
    expect(actMoneyWords(2023, [actRow(5_600_000_000, 4_800_000_000, 3_600_000_000)])).toMatch(
      /appropriated \$5\.6 billion through one line .* \$4\.8 billion available, \$800\.0 million less than the act printed/,
    );
    expect(actMoneyWords(2023, [actRow(100, 120, 100)])).toMatch(/with money carried in from earlier years/);
  });
  it("writes a figure for a narrow cell", () => {
    expect(shortDollars(395_300_000)).toBe("$395.3M");
    expect(shortDollars(1_420_000_000)).toBe("$1.4B");
    expect(shortDollars(850_000)).toBe("$850K");
    expect(shortDollars(4_200)).toBe("$4,200");
  });
});

const execRow = (agency: string, name: string, actual: number, table = "BY APPROPRIATED FUND") =>
  ({
    agency,
    table,
    name,
    fiscal_year: 2022,
    thousands: { actual },
    from: { actual: { book: 2024, label: "FY 2022 Actual", page: 9, source_url: null } },
  }) as ExecRow;

describe("a year from the budget office", () => {
  it("writes OSPB's thousands in dollars", () => {
    expect(fromThousands(584292.9)).toBe(584292900);
    expect(fromThousands(undefined)).toBeNull();
  });
  it("keeps the appropriated funds by agency, the total apart, the largest first", () => {
    const a = execAgencies([
      execRow("Corrections", "Agency Total - Appropriated Funds", 584292.9),
      execRow("Corrections", "General Fund", 545086.6),
      execRow("Corrections", "Corrections Fund", 30312.4),
      execRow("Corrections", "Inmate Store", 999, "Non - Appropriated Funds Expenditures"),
      execRow("Education", "General Fund", 900000),
    ]);
    expect(a.map((x) => x.agency)).toEqual(["Education", "Corrections"]);
    expect(a[1].actual).toBe(584292900);
    expect(a[1].funds.map((f) => f.name)).toEqual(["General Fund", "Corrections Fund"]);
  });
  it("says whose figures they are", () => {
    expect(
      execYearWords(2022, execAgencies([execRow("Corrections", "Agency Total - Appropriated Funds", 584292.9)])),
    ).toMatch(
      /^The State's Annual Financial Report for fiscal 2022 .* is not held\. In its place, the Governor's budget office \(OSPB\) .* fiscal 2024 agency book: \$584\.3 million across one agency\. These are OSPB's figures/,
    );
  });
});

const agencyYear = (fy: number, general: number | null, ospb?: number) =>
  ({
    fiscal_year: fy,
    afr: general == null ? null : { lines: 1, general, capital: 0, expended: general },
    executive_budget_actual: ospb == null ? null : { thousands: ospb, book: fy + 2, page: 1, source_url: null },
  }) as AgencyYear;

describe("an agency across the years", () => {
  it("says its finding from the first and last report it is in", () => {
    expect(agencyFinding("Corrections", [agencyYear(2002, 588_200_700), agencyYear(2023, 1_510_013_300)])).toBe(
      "Appropriations to Corrections, with supplementals, rose from $588.2 million in fiscal 2002 to $1.5 billion in fiscal 2023.",
    );
    // a peak between the ends, a quarter or more above both, is worth a word; a steady run is not
    expect(
      agencyFinding("Administration", [
        agencyYear(2011, 133_800_000),
        agencyYear(2020, 554_000_000),
        agencyYear(2025, 139_600_000),
      ]),
    ).toBe(
      "Appropriations to Administration, with supplementals, rose from $133.8 million in fiscal 2011 to $139.6 million in fiscal 2025, peaking at $554.0 million in fiscal 2020.",
    );
    expect(agencyFinding("X", [agencyYear(2022, null, 5)])).toBe(
      "X: the budget office's actual for its appropriated funds, 1 year.",
    );
  });
  it("steps the dollar axis cleanly and writes its figures short", () => {
    expect(dollarSteps(1_533_192_375)).toEqual({ top: 2_000_000_000, ticks: [0, 500_000_000, 1e9, 1.5e9, 2e9] });
    expect([0, 500_000_000, 1.5e9, 2e9].map(axisDollars)).toEqual(["$0", "$500M", "$1.5B", "$2B"]);
  });
  it("keeps end labels apart", () => {
    expect(spaceLabels([{ y: 100 }, { y: 104 }, { y: 200 }], 15).map((l) => l.y)).toEqual([100, 115, 200]);
    // a two-line label keeps the next one clear of its second line
    expect(spaceLabels([{ y: 100, lines: 2 }, { y: 110 }], 15).map((l) => l.y)).toEqual([100, 130]);
  });
});

describe("a person's votes by bill", () => {
  it("reads a bill number as a reader types it, and nothing short of one", () => {
    expect(billQuery("sb 1227")).toBe("SB1227");
    expect(billQuery("HCR2001")).toBe("HCR2001");
    expect(billQuery("SB")).toBeNull();
    expect(billQuery("water")).toBeNull();
    expect(spanYears([{ date: "2017-05-10" }, { date: "2009-06-11" }, { date: "2017-04-01" }] as Vote[])).toEqual([
      "2009",
      "2017",
    ]);
  });
});

const askSource = (book: number) => ({ book, label: "", page: 1, source_url: null });

const askRow = (fy: number, t: Record<string, number>, name = "Agency Total - Appropriated Funds") => ({
  agency: "Department of Corrections",
  agency_key: "DCA",
  table: "BY APPROPRIATED FUND",
  name,
  fiscal_year: fy,
  thousands: t,
  from: Object.fromEntries(Object.keys(t).map((k) => [k, askSource(fy)])),
});

describe("the Governor's recommendation beside the appropriation", () => {
  const rows = [
    askRow(2026, { recommendation: 1639181.8, appropriation: 1637564.7 }),
    askRow(2027, { recommendation: 1782216.5 }),
    askRow(2022, { appropriation: 1337641.3 }),
    askRow(2022, { recommendation: 1284700 }),
    askRow(2022, { actual: 584292.9 }),
    askRow(2022, { recommendation: 5 }, "General Fund"),
  ];
  it("merges a year's figures across books and leaves out the fund rows", () => {
    const y = askYears(rows as ExecRow[]);
    expect(y.map((x) => x.fy)).toEqual([2027, 2026, 2022]);
    expect(y[2]).toMatchObject({ recommended: 1284700000, appropriated: 1337641300 });
  });
  it("says the difference, and what is not yet appropriated", () => {
    const y = askYears(rows as ExecRow[]);
    expect(askDifference(y[1])).toBe("$1.6 million less than recommended");
    expect(askDifference(y[0])).toBeNull();
    const w = askWords(y);
    expect(w).toContain(
      "recommended $1,639,181,800 from the agency's appropriated funds; the appropriation was $1,637,564,700",
    );
    expect(w).toContain("above the recommendation in 1 and below it in 1");
    expect(w).toContain("For fiscal 2027 (July 2026 to June 2027), the Governor has recommended $1.8 billion");
  });
});

const tot = (key: string, fy: number, kind: string, k: number, book: number, extra: Record<string, number> = {}) => ({
  agency: key === "DCA" ? "Department of Corrections" : key === "NEW" ? "New Board" : "Old Board",
  agency_key: key,
  table: "BY APPROPRIATED FUND",
  name: "Agency Total - Appropriated Funds",
  fiscal_year: fy,
  thousands: { [kind]: k, ...extra },
  from: { [kind]: { book, label: "", page: 105, source_url: "https://example.test/b.pdf" } },
});

describe("the Governor's recommendations, agency by agency", () => {
  const recs = [
    tot("DCA", 2027, "recommendation", 1782216.5, 2027, { change: 144651.8 }),
    tot("NEW", 2027, "recommendation", 3000, 2027, { change: 3000 }),
    tot("DCA", 2026, "recommendation", 1639181.8, 2026),
  ];
  const approps = [
    tot("DCA", 2026, "appropriation", 1637564.7, 2027),
    tot("NEW", 2026, "appropriation", 0, 2027),
    tot("DCA", 2026, "appropriation", 1611931, 2026), // fiscal 2026 as the fiscal 2026 book printed it: not the year before
    tot("OLD", 2027, "appropriation", 1000, 2028),
  ];
  it("compares the recommendation with the year before as the same book prints it, as the book's change does", () => {
    const a = asks(2027, recs as ExecRow[], approps as ExecRow[], true);
    const dca = a.find((x) => x.key === "DCA")!;
    expect(dca).toMatchObject({ recommended: 1782216500, prior: 1637564700, appropriated: null });
    expect(dca.recommended! - dca.prior!).toBe(fromThousands(144651.8));
    expect(changeWords(dca)).toBe("+$144,651,800 (8.8%)");
    expect(changeWords(a.find((x) => x.key === "NEW")!)).toBe("+$3,000,000 (from none)");
  });
  it("keeps an agency appropriated with no recommendation, and says so", () => {
    const a = asks(2027, recs as ExecRow[], approps as ExecRow[], true);
    expect(a.find((x) => x.key === "OLD")).toMatchObject({ recommended: null, appropriated: 1000000 });
    const w = askYearWords(2027, a);
    expect(w).toContain("more than fiscal 2026's appropriation for 2 agencies, less for 0.");
    expect(w).toContain("The largest increase was for Department of Corrections: $144.7 million more.");
    expect(w).toContain(
      "A fiscal 2027 appropriation is read from the fiscal 2028 book for one agency with no recommendation read here.",
    );
    expect(askFiscalYears(recs as ExecRow[])).toEqual([2027, 2026]);
    // the counts are the finding; the rest follows the filters
    expect(askYearParts(2027, a)[0]).toContain("more than fiscal 2026's appropriation for 2 agencies, less for 0.");
    expect(askFinding(2027, a)).toBe(
      "The Governor asked more than fiscal 2026's appropriation for 2 agencies, less for 0.",
    );
    expect(askFinding(2027, a, "general")).toBe(
      "The Governor asked more than fiscal 2026's General Fund appropriation for 2 agencies, less for 0.",
    );
    expect(askVitals(2027, a, false).map((v) => [v.label, v.value, v.note])).toEqual([
      ["Agencies", "3", "2 with a recommendation"],
      ["Asked more", "2", "than fiscal 2026"],
      ["Asked less", "0", "than fiscal 2026"],
    ]);
    expect(askVitals(2027, a, true).map((v) => v.label)).toContain("Appropriated more");
  });
  it("sorts by change with nothing to compare last", () => {
    const a = asks(2027, recs as ExecRow[], approps as ExecRow[], true);
    expect(sortAsks(a, "up").map((x) => x.key)).toEqual(["DCA", "NEW", "OLD"]);
    expect(sortAsks(a, "down").map((x) => x.key)).toEqual(["NEW", "DCA", "OLD"]);
    expect(sortAsks(a, "size").map((x) => x.key)).toEqual(["DCA", "NEW", "OLD"]);
  });
});

describe("the year's appropriation against the recommendation", () => {
  // fiscal 2015: Economic Security recommended whole, then printed by the next book without Child Safety, split off
  const recs = [tot("DCA", 2015, "recommendation", 1000000, 2015), tot("OLD", 2015, "recommendation", 2000, 2015)];
  const later = [
    tot("DCA", 2015, "appropriation", 500000, 2016),
    tot("NEW", 2015, "appropriation", 500000, 2016),
    tot("OLD", 2015, "appropriation", 2000.2, 2016),
  ];
  it("gives each agency's difference and the year's counts, naming no agency", () => {
    const a = asks(2015, recs as ExecRow[], later as ExecRow[], true);
    expect(againstWords(a.find((x) => x.key === "DCA")!)).toBe("$500,000,000 below the recommendation");
    expect(againstWords(a.find((x) => x.key === "OLD")!)).toBe("as recommended");
    expect(againstWords(a.find((x) => x.key === "NEW")!)).toBeNull();
    const w = againstYearWords(2015, a)!;
    expect(w).toContain(
      "Fiscal 2015's appropriation, as the fiscal 2016 book prints it, was above the recommendation for no agency, below it for 1 and the same for 1.",
    );
    expect(w).toContain("not only the Legislature's choice");
    expect(w).not.toContain("Corrections");
    expect(againstYearWords(2015, asks(2015, recs as ExecRow[], [], false))).toBeNull();
    expect(a.find((x) => x.key === "DCA")!.reorgs).toBeUndefined();
    expect(sortAsks(a, "below").map((x) => x.key)).toEqual(["DCA", "OLD", "NEW"]);
    expect(sortAsks(a, "above").map((x) => x.key)).toEqual(["OLD", "DCA", "NEW"]);
  });
});

describe("an agency split, merged or renamed", () => {
  const des = {
    kind: "split",
    fiscal_years: [2015],
    act: "Laws 2014, 2nd Special Session, ch. 1",
    note: "Child Safety was established from DES.",
    role: "from",
  };
  it("marks the agency in the year's list and says how many", () => {
    const recs = [tot("DCA", 2015, "recommendation", 1000000, 2015)];
    const later = [{ ...tot("DCA", 2015, "appropriation", 500000, 2016), reorganisation: [des] }];
    const a = asks(2015, recs as ExecRow[], later as ExecRow[], true);
    expect(a[0].reorgs).toEqual([des]);
    expect(askYearWords(2015, a)).toContain(
      "Of the agencies here, one was split, merged or renamed in these years; each is marked under its name.",
    );
    expect(reorgWords(des as Reorg)).toBe("Part split off to another agency in fiscal 2015");
    expect(reorgWords({ ...des, role: "to" } as Reorg)).toBe("Formed from another agency in fiscal 2015");
    expect(reorgWords({ ...des, kind: "renamed", role: "same", fiscal_years: [2023, 2020] } as Reorg)).toBe(
      "Printed under another name in fiscal 2020 to 2023",
    );
    expect(reorgsOf([{ reorganisation: [des] }, { reorganisation: [des] }])).toHaveLength(1);
  });
});

const gf = (fy: number, kind: string, k: number, book: number, name = "General Fund") => ({
  ...tot("DCA", fy, kind, k, book),
  name,
});

describe("the Governor's recommendations, General Fund alone", () => {
  it("reads only the General Fund rows and says so", () => {
    const recs = [
      gf(2027, "recommendation", 1500000, 2027),
      gf(2027, "recommendation", 9, 2027, "General Fund - Other"),
    ];
    const a = asks(2027, recs as ExecRow[], [gf(2026, "appropriation", 1400000, 2027)] as ExecRow[], false, "general");
    expect(a).toHaveLength(1);
    expect(a[0]).toMatchObject({ recommended: 1500000000, prior: 1400000000 });
    expect(askYearWords(2027, a, "general")).toContain(
      "recommended more General Fund money than fiscal 2026's General Fund appropriation for one agency",
    );
    expect(asks(2027, recs as ExecRow[], [], false)).toHaveLength(0);
  });
});

describe("an election's name in a filing", () => {
  it("names each election a list can be for", () => {
    expect(electionWords({ year: 2020, election: "ppe" })).toBe("2020 Presidential preference election");
    expect(electionWords({ year: 2018, election: "special_primary" })).toBe("2018 Special primary");
    expect(electionWords({ year: 2022, election: "general" })).toBe("2022 General");
    expect(electionWords({ year: 2030, election: "recall_x" })).toBe("2030 Recall x");
  });
});

const officeRow = (office: string) => ({ office });

describe("a district's filings in a sentence", () => {
  it("counts them by office, in the lists' order", () => {
    const o = officeRow;
    expect(filingsByOffice([o("State Senator"), o("State Senator"), o("State Representative")])).toBe(
      "2 filings for State Senator and 1 for State Representative",
    );
    expect(filingsByOffice([o("U.S. Representative")])).toBe("1 filing for U.S. Representative");
  });
});

describe("a measure's source note beside its links", () => {
  it("keeps the words and both parentheses, without the address", async () => {
    const { measureSourceWords, measureSourceLinks } = await import("../src/components/Measures.tsx");
    const note =
      "page OCR; yes from the memo (Legislative Council's election results memo https://www.azleg.gov/x.pdf)";
    expect(measureSourceWords(note)).toBe("page OCR; yes from the memo (Legislative Council's election results memo)");
    expect(measureSourceLinks(note)).toEqual(["https://www.azleg.gov/x.pdf"]);
    expect(measureSourceWords("canvass (https://x.example/a.pdf)")).toBe("canvass");
  });
});

describe("the roll calls' years in words", () => {
  it("names each chamber's runs from coverage", async () => {
    const { floorYearsWords } = await import("../src/routes/Bill.tsx");
    expect(
      floorYearsWords({
        senate: [
          [1997, 2002],
          [2007, 2025],
        ],
        house: [
          [1997, 2002],
          [2009, 2009],
          [2014, 2025],
        ],
      }),
    ).toBe("the Senate for 1997 to 2002 and 2007 to 2025, and the House for 1997 to 2002, 2009 and 2014 to 2025");
  });
});

describe("an act's vetoed sections", () => {
  it("counts sections, not rows", async () => {
    const { vetoedSections } = await import("../src/routes/Bill.tsx");
    expect(vetoedSections([{ act_section: "6" }, { act_section: "6" }, { act_section: "9" }])).toBe(2);
  });
});

const k = (kind: string | null, description = "") => kindVital({ kind, description, subject: null, referred_by: null });

describe("a proposition's opening", () => {
  it("states the result and gives the counts as vitals", () => {
    const m = {
      year: 2007,
      number: 207,
      election: "2006 General",
      yes: 955533,
      no: 519161,
      passed: true,
      kind: "initiative",
      votes_source: "page OCR",
      voter_protected: true,
      act: { id: 1, chapter: "PROP-207", label: "Proposition 207 (2006 General)", changes: 9 },
    } as unknown as Measure;
    expect(measureOutcome(m)).toBe("Passed, 955,533 to 519,161 (64.8% yes) at the 2006 General election.");
    expect(measureVitals(m).map((v) => [v.label, v.value, v.note])).toEqual([
      ["Yes", "955,533", "64.8%"],
      ["No", "519,161", undefined],
      ["Kind", "Initiative", undefined],
      ["Statutes changed", "9", "voter-protected"],
    ]);
    expect(k("constitutional amendment, referred by the Legislature")).toEqual({
      label: "Kind",
      value: "Constitutional amendment",
      note: "referred by the Legislature",
    });
    expect(k("salary commission recommendation")).toMatchObject({ value: "Salary commission recommendation" });
    expect(k(null, "An Initiative Measure amending the Constitution")).toMatchObject({
      value: "Initiative",
      note: "amending the constitution",
    });
    expect(k(null, "a concurrent resolution amending the constitution")).toMatchObject({
      value: "Referred",
      note: "by the Legislature, amending the constitution",
    });
    expect(k(null, "Fire districts")).toMatchObject({ value: "Not said" });
  });
});

describe("a governor's message's figures", () => {
  it("say the governor and date are the first message's where a session heard several", async () => {
    const { messageVitals } = await import("../src/routes/Documents.tsx");
    const v = messageVitals(
      { governor: "JANET NAPOLITANO", date: "2009-01-12", messages: 2, governor_from: "heading" },
      40000,
    );
    expect(v[0]).toMatchObject({ label: "Governor", value: "Janet Napolitano", note: "the first message's" });
    expect(v[1].note).toContain("the first message's");
    expect(v[3]).toMatchObject({ value: "2", note: "one after another below" });
  });

  it("name where a governor the message does not name comes from, and nothing extra for one message", async () => {
    const { messageVitals } = await import("../src/routes/Documents.tsx");
    const v = messageVitals({ governor: "SIDNEY P. OSBORN", messages: 1, governor_from: "session_signatures" }, 7198);
    expect(v[0].note).toBe("signed the session's acts");
    expect(v[3].value).toBeNull();
  });
});

describe("the elections page's From note", () => {
  it("gives both days where civicAPI's later count fills some races", async () => {
    const { countNote } = await import("../src/routes/Elections.tsx");
    expect(countNote("as of Nov 12", "2026-11-12T09:06:28-07:00", "2026-11-19T15:21:45-07:00")).toBe(
      "unofficial, as of Nov 12 and Nov 19",
    );
    expect(countNote("as of Nov 12", "2026-11-19T09:06:28-07:00", "2026-11-19T15:21:45-07:00")).toBe(
      "unofficial, as of Nov 19",
    );
    expect(countNote("as of Nov 12, 2026 at 9:06 am, Arizona time", "2026-11-12T09:06:28-07:00", null)).toBe(
      "unofficial, as of Nov 12, 2026 at 9:06 am, Arizona time",
    );
  });
});

describe("a member note's sources", () => {
  it("splits outside parentheses, names a slug's session, and puts the sources after what happened", async () => {
    const { noteClauses, eventsFirst, rosterNote } = await import("../src/routes/Session.tsx");
    const carried =
      "not on the session's printed roster: carried from the legislature's earlier roster (47th-legislature-1st-regular-session; party and seat as there), as the record of the change has them leave during this session (the State Library's page); resigned 2006-03-23; succeeded by Edward \"Ed\" Zachary Ableser, seated 2006-03-30";
    expect(noteClauses(carried)).toHaveLength(3);
    // as the builds from 2026-11-30 write it: the session in words, no "; " inside the parentheses
    const named =
      "not on the session's printed roster: carried from the legislature's earlier roster, that of the 47th Legislature, 1st Regular Session (party and seat as there), as the record of the change has them leave during this session (the State Library's page); died 2006-03-10; succeeded by Chuck Gray";
    expect(eventsFirst(named).sources).toEqual([
      "not on the printed roster, carried with the party and seat from the roster of the 47th Legislature, 1st Regular Session, since the State Library's page has them leave during this session",
    ]);
    const mark = "the roster prints “*Deceased” before the name: the seat's earlier member, deceased";
    expect(eventsFirst(`${mark}; appointed to succeed Elijah Allen (died)`)).toEqual({
      events: ["appointed to succeed Elijah Allen (died)"],
      sources: [mark],
    });
    expect(eventsFirst("marked * on the roster: deceased; died").sources).toEqual(["marked * on the roster: deceased"]);
    expect(rosterNote(carried)).toBe(
      'resigned Mar 23, 2006; succeeded by Edward "Ed" Zachary Ableser, seated Mar 30, 2006; not on the printed roster, carried with the party and seat from the roster of the 47th Legislature, 1st Regular Session, since the State Library\'s page has them leave during this session',
    );
    expect(eventsFirst("marked * on the roster; OCR misread as Rlijah Allen; died")).toEqual({
      events: ["died"],
      sources: ["marked * on the roster", "OCR misread as Rlijah Allen"],
    });
  });
  it("keeps an acronym's capitals where a clause opens on one", async () => {
    const { changeNote } = await import("../src/routes/Person.tsx");
    expect(
      changeNote("marked * on the roster; OCR misread as Rlijah Allen; died; succeeded by William S. Porter"),
    ).toBe("died; succeeded by William S. Porter; marked * on the roster; OCR misread as Rlijah Allen");
    // the career's sentence leaves the sources to the term's row
    expect(changeNote("OCR misread as Rlijah Allen; died", "", false)).toBe("died");
  });
});

describe("the session's governor, how known", () => {
  it("says the source, and another governor who signed the vetoes", () => {
    expect(
      governorHow("Janet Napolitano", "opening message", [
        { name: "Jan Brewer", letters: 24, first: "2009-03-03", last: "2009-07-01" },
      ]),
    ).toBe("by the opening message; Jan Brewer signed 24 veto letters (Mar 3 to Jul 1, 2009)");
    expect(
      governorHow("Katie Hobbs", "opening message", [
        { name: "Katie Hobbs", letters: 168, first: "2025-01-30", last: "2025-06-27" },
      ]),
    ).toBe("by the opening message");
    expect(governorHow("Rose Mofford", "officials list", null)).toBe("by the officials list");
    expect(
      governorHow("X", null, [{ name: "Wesley Bolin", letters: 1, first: "1978-01-20", last: "1978-01-20" }]),
    ).toBe("Wesley Bolin signed a veto letter (Jan 20, 1978)");
  });
});

describe("governorHow, from signatures (builds from 2026-12-06)", () => {
  it("says how the name is known", () => {
    expect(governorHow("R. C. Stanford", "signatures", [])).toBe("by the signature its Session Laws print");
    expect(
      governorHow("Sidney P. Osborn", "veto letters", [
        { name: "Sidney P. Osborn", letters: 3, first: "1943-03-01", last: "1943-03-10" },
      ]),
    ).toBe("as the signer of its veto letters");
  });
});
