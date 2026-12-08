import type { Caveat } from "../src/api.ts";
import { describe, expect, it } from "vitest";
import {
  checksWords,
  missingCandidates,
  unreadRows,
  verdictWords,
  electionHref,
  electionKind,
  groupRaces,
  legislatureElected,
  officeGroup,
  partyCode,
  partyWord,
  raceName,
  resultWords,
  seatsOf,
  type Candidate,
  type Race,
  unopposed,
} from "../src/components/Elections.tsx";

const c = (over: Partial<Candidate>): Candidate => ({
  election: "2022 General",
  election_year: 2022,
  office: "State Senator",
  district: 4,
  party: "DEM",
  candidate: "A",
  write_in: false,
  winner: false,
  votes: 0,
  counties: {},
  checked: true,
  checks: null,
  page: 3,
  read: "text",
  source_url: null,
  member_id: null,
  ...over,
});

describe("elections", () => {
  it("sorts offices into the page's three groups", () => {
    expect(officeGroup("State Representative")).toBe("legislature");
    expect(officeGroup("U.S. Representative in Congress")).toBe("congress");
    expect(officeGroup("Corporation Commissioner")).toBe("statewide");
  });

  it("makes one race per party in a primary, one in a general, the leader first", () => {
    const races = groupRaces([
      c({ election: "2022 Primary", party: "REP", candidate: "R1", votes: 5 }),
      c({ election: "2022 Primary", party: "DEM", candidate: "D1", votes: 3 }),
      c({ election: "2022 Primary", party: "REP", candidate: "R2", votes: 9 }),
    ]);
    expect(races.map((r) => [r.party, r.candidates.map((x) => x.candidate), r.total])).toEqual([
      ["DEM", ["D1"], 3],
      ["REP", ["R2", "R1"], 14],
    ]);
    expect(groupRaces([c({ party: "DEM" }), c({ party: "REP", candidate: "B" })])).toHaveLength(1);
  });

  it("orders statewide offices as the executive is listed, then a district's Senate race before its House race", () => {
    const races = groupRaces([
      c({ office: "Attorney General", district: null }),
      c({ office: "Governor", district: null }),
      c({ office: "State Representative", district: 4 }),
      c({ office: "State Senator", district: 4 }),
      c({ office: "State Representative", district: 1 }),
    ]);
    expect(races.map(raceName)).toEqual([
      "Governor",
      "Attorney General",
      "State Representative, district 1",
      "State Senator, district 4",
      "State Representative, district 4",
    ]);
  });

  it("names a race and its party in words", () => {
    expect(raceName({ office: "Governor", district: null, party: "REP" })).toBe("Governor, Republican primary");
    expect(
      raceName({
        office: "President",
        district: null,
        party: "GRN",
        election: "2012 Presidential Preference",
      }),
    ).toBe("President, Green presidential preference");
    expect(partyWord("NON")).toBe("No party");
    expect(partyWord("XYZ")).toBe("Listed as “XYZ”");
    // No Labels, renamed the Arizona Independent Party for 2026
    expect(partyWord("NOL", 2024)).toBe("No Labels");
    expect(partyWord("NOL", 2026)).toBe("Arizona Independent");
  });
  it("reads a party as the index's one code where it has one, else as printed", () => {
    expect(partyCode({ party: "I", party_code: "IND" })).toBe("IND");
    expect(partyCode({ party: "IND", party_code: "IND" })).toBe("IND");
    // an index built before party_code, and one that read no party in the printed code
    expect(partyCode({ party: "I" })).toBe("I");
    expect(partyCode({ party: "JOS", party_code: null })).toBe("JOS");
  });

  it("counts a race's seats from its winners", () => {
    const [r] = groupRaces([c({ winner: true }), c({ candidate: "B", winner: true }), c({ candidate: "C" })]);
    expect(seatsOf(r)).toBe(2);
  });

  it("says a canvass check in words", () => {
    expect(checksWords("no TOTAL")).toBe("The canvass prints no total for this candidate.");
    expect(checksWords("counties sum to 48,190, TOTAL 18,190")).toBe(
      "The counties add up to 48,190, but the canvass prints a total of 18,190.",
    );
  });

  it("finds the Legislature an election chose", () => {
    expect(legislatureElected(2022)).toBe(56);
    expect(legislatureElected(2010)).toBe(50);
  });

  it("says where a winner the canvass does not mark comes from", () => {
    expect(resultWords({ winner: false }, false)).toBeNull();
    expect(resultWords({ winner: true, winner_by: "canvass" }, false)).toEqual({
      word: "Elected",
      short: null,
      basis: null,
    });
    expect(resultWords({ winner: true, winner_by: "general" }, true)?.word).toBe("Nominated");
    expect(resultWords({ winner: true, winner_by: "roster" }, false)?.basis).toMatch(/roster/);
    expect(resultWords({ winner: true, winner_by: "votes and officials" }, false)).toMatchObject({
      short: "by the votes and officials list",
      basis: expect.stringMatching(/one for each seat, and is on the officials list of the next term/),
    });
  });
});

describe("electionHref", () => {
  it("opens the Elections page at the race's election, offices and district", () => {
    expect(
      electionHref(
        c({
          election: "2022 General",
          election_year: 2022,
          office: "State Senator",
          district: 3,
        }),
      ),
    ).toBe("/elections?year=2022&district=3");
    expect(
      electionHref(
        c({
          election: "2012 Special Primary",
          election_year: 2012,
          office: "State Representative",
          district: 8,
        }),
      ),
    ).toBe("/elections?year=2012&election=special-primary&district=8");
    expect(
      electionHref(
        c({
          election: "2018 General",
          election_year: 2018,
          office: "Governor",
          district: null,
        }),
      ),
    ).toBe("/elections?year=2018&office=statewide");
    expect(electionKind("2024 Presidential Preference")).toBe("presidential-preference");
  });
});

const runner = (winner: boolean, write_in = false) => ({ winner, write_in }) as Candidate;

describe("unopposed", () => {
  it("is a race with no more names on the ballot than winners, write-ins aside", () => {
    expect(unopposed({ candidates: [runner(true)] } as Race)).toBe(true);
    expect(unopposed({ candidates: [runner(true), runner(false, true)] } as Race)).toBe(true);
    expect(unopposed({ candidates: [runner(true), runner(false)] } as Race)).toBe(false);
    expect(unopposed({ candidates: [runner(true), runner(true)] } as Race)).toBe(true);
    expect(unopposed({ candidates: [runner(false)] } as Race)).toBe(false);
  });
});

const row = (candidate: string, party: string, votes: number | null, extra: object = {}) =>
  ({
    election: "2018 General",
    office: "Governor",
    district: null,
    party,
    candidate,
    votes,
    checked: true,
    write_in: false,
    winner: false,
    winner_by: null,
    counties: {},
    ...extra,
  }) as Candidate;

describe("a race's answer", () => {
  it("gives the winner and margin only when every figure is read", () => {
    const [r] = groupRaces([
      row("Doug Ducey", "REP", 1330863, { winner: true, winner_by: "canvass" }),
      row("David Garcia", "DEM", 994341),
    ]);
    expect(verdictWords(r)).toBe("Elected: Doug Ducey, by 336,522 votes (14.5 points) over David Garcia.");
    const [u] = groupRaces([row("A", "DEM", 40911, { winner: true, winner_by: "canvass" }), row("B", "REP", null)]);
    expect(verdictWords(u)).toBe("Elected: A.");
    expect(unreadRows(u)).toHaveLength(1);
  });
  it("names the leader where no winner is marked, and flags a one-seat general missing a major party", () => {
    const [r] = groupRaces([row("Katie Hobbs", "DEM", 1176384), row("Steve Gaynor", "REP", 1156132)]);
    expect(verdictWords(r)).toContain("Katie Hobbs has the most votes, by 20,252 votes");
    const note =
      "A candidate's row in this race could not be read from the canvass, so no winner is marked; the next term's holder (Bert Romero, from the officials list) is not among the rows read.";
    const [m] = groupRaces([row("Verne McCutchan", "REP", 246218, { race_note: note })]);
    expect(verdictWords(m)).toBe(note);
    const [lone] = groupRaces([row("Kim Allen", "LBT", 15227, { winner: true, winner_by: "votes" })]);
    expect(missingCandidates(lone)).toBe(true);
    expect(unopposed(lone)).toBe(false);
  });
});

describe("seats", () => {
  it("takes the index's seat count over the winner marks", () => {
    const [r] = groupRaces([
      row("A", "DEM", 10, {
        office: "State Representative",
        district: 1,
        seats: 2,
        winner: true,
        winner_by: "canvass",
      }),
      row("B", "REP", 9, {
        office: "State Representative",
        district: 1,
        seats: 2,
      }),
      row("C", "REP", 8, {
        office: "State Representative",
        district: 1,
        seats: 2,
      }),
    ]);
    expect(seatsOf(r)).toBe(2);
    // a two-seat race gives no margin over the runner-up, who may also have won
    expect(verdictWords(r)).toBe("Elected: A.");
  });
});

import { unofficialWords } from "../src/format.ts";
import { ticketWords } from "../src/components/Elections.tsx";
import { votesFrom, type Measure } from "../src/components/Measures.tsx";

describe("an unofficial count", () => {
  it("dates the count from the note that carries it", () => {
    expect(unofficialWords("as of 2026-11-12T18:00")).toBe("Unofficial count, as of Nov 12");
    expect(unofficialWords(null, "results as of November 12, 2026")).toBe("Unofficial count, as of Nov 12");
    expect(unofficialWords(null)).toBe("Unofficial count");
    expect(votesFrom("unofficial results, Secretary of State, 2026-11-12")).toBe("Results site");
    expect(votesFrom("unofficial results: Secretary of State's results export as of 2026-11-20 10:20 MST")).toBe(
      "Results export",
    );
  });
  it("marks no winner, names the leader of a one-seat race, and does not flag the figures unchecked", () => {
    const u = {
      status: "unofficial" as const,
      checked: false,
      checks: "as of 2026-11-12",
    };
    const [r] = groupRaces([
      row("Katie Hobbs", "DEM", 1200000, {
        ...u,
        office: "Governor and Lieutenant Governor",
      }),
      row("Andy Biggs", "REP", 1100000, {
        ...u,
        office: "Governor and Lieutenant Governor",
      }),
    ]);
    expect(unreadRows(r)).toHaveLength(0);
    expect(verdictWords(r)).toMatch(
      /^Unofficial count, as of Nov 12: no winner is marked before the canvass; Katie Hobbs leads, by 100,000 votes/,
    );
  });
  it("names who leads for a two-seat race's seats, and the gap that decides the last of them", () => {
    const u = { status: "unofficial" as const, checked: false, checks: "as of 2026-11-12", seats: 2 };
    const house = (rows: [string, string, number][]) =>
      groupRaces(rows.map(([n, p, v]) => row(n, p, v, { ...u, office: "State Representative", district: 4 })))[0];
    expect(
      verdictWords(
        house([
          ["Tammy Caputi", "DEM", 58505],
          ["Matt Gress", "REP", 57000],
          ["Pamela Carter", "REP", 55000],
        ]),
      ),
    ).toBe(
      "Unofficial count, as of Nov 12: no winner is marked before the canvass; Tammy Caputi and Matt Gress lead for the 2 seats, Matt Gress by 2,000 votes over Pamela Carter.",
    );
    expect(
      verdictWords(
        house([
          ["Ann One", "DEM", 500],
          ["Bo Two", "DEM", 400],
        ]),
      ),
    ).toMatch(/Ann One and Bo Two are the only candidates for the 2 seats\.$/);
    // a tie for the last seat names no one ahead
    expect(
      verdictWords(
        house([
          ["Ann One", "DEM", 500],
          ["Bo Two", "DEM", 400],
          ["Cy Three", "REP", 400],
        ]),
      ),
    ).toBe("Unofficial count, as of Nov 12: no winner is marked before the canvass.");
  });
  it("names a joint ticket's running mate in words, a party code it does not know as printed", () => {
    const office = "Governor and Lieutenant Governor";
    expect(ticketWords("Andy Biggs (REP) / Sine Kerr (REP)", office)).toBe(
      "with Sine Kerr, Republican, for Lieutenant Governor",
    );
    expect(ticketWords("Katie Hobbs (DEM) / John Giles (PND)", office)).toBe(
      "with John Giles, listed as “PND”, for Lieutenant Governor",
    );
    expect(ticketWords("Janet Weninger", "State Representative")).toBeNull();
  });
});

import { measureWords } from "../src/components/Measures.tsx";

describe("the results site's ballot wording", () => {
  it("is put in sentence case, keeping the Legislature and the Constitution", () => {
    expect(
      measureWords({
        description: "Proposed Amendment To The Constitution By The Legislature Relating To Taxation",
        description_source: "ballot wording (Secretary of State's results site)",
      }),
    ).toBe("Proposed amendment to the Constitution by the Legislature relating to taxation");
  });
});

import { scopedEnv } from "../src/routes/Documents.tsx";

const measure = (status?: string) => ({ number: 1, year: 2026, election: "2026 General", status }) as Measure;

describe("the ballot measures page's notes", () => {
  const env = {
    caveats: [
      { code: "unofficial_results", text: "8 of 425 measures are an unofficial count (2026 General) from …" },
      { code: "ocr_text", text: "Votes are read by OCR from the printed canvass." },
      { code: "parser_recall", text: "Some printed table layouts give a measure without its votes." },
    ],
  };
  it("keeps the unofficial-count note only where one is shown, and the canvass's notes only where one is", () => {
    expect(scopedEnv(env, [measure("unofficial"), measure("unofficial")]).caveats.map((x: Caveat) => x.text)).toEqual([
      "All 2 measures here are an unofficial count (2026 General) from …",
    ]);
    expect(scopedEnv(env, [measure()]).caveats.map((x: Caveat) => x.code)).toEqual(["ocr_text", "parser_recall"]);
    expect(scopedEnv(env, [], [measure(), measure("unofficial")]).caveats[0].text).toMatch(
      /^1 of the 2 measures here are/,
    );
  });
});

import { ownRaceNotes } from "../src/components/Elections.tsx";

describe("the notes over a person's own races", () => {
  it("count the person's races, where the index counts candidates", () => {
    const [first, second, third] = ownRaceNotes([
      {
        code: "unofficial_results",
        text: "1 of 14 candidates are an unofficial count (2026 General) from the results site.",
      },
      {
        code: "ocr_text",
        text: "3 of 14 candidates' figures are not checked: their counties do not sum to the total.",
      },
      { code: "winner_inferred", text: "2 winners are not marked in the canvass as read." },
    ]);
    expect(first.text).toBe("1 of this person's 14 races is an unofficial count (2026 General) from the results site.");
    expect(second.text).toBe(
      "3 of this person's 14 races have figures that are not checked: their counties do not sum to the total.",
    );
    expect(third.text).toBe("2 winners are not marked in the canvass as read.");
  });
});

import { unofficialSourceWords } from "../src/components/Measures.tsx";

describe("an unofficial measure's page", () => {
  it("gives the source and its time in words, the link kept", () => {
    expect(
      unofficialSourceWords(
        "unofficial results: Secretary of State's results site as of 2026-11-12 09:06 MST, not canvassed https://example.test/r",
        "2026-11-12T09:06:28-07:00",
      ),
    ).toBe(
      "The Secretary of State's results site as of Nov 12, 2026 at 9:06 am, Arizona time, not canvassed; https://example.test/r",
    );
  });
  it('says the one measure\'s figures are unofficial, not "all 1 measures"', () => {
    const env = {
      caveats: [{ code: "unofficial_results", text: "8 of 425 measures are an unofficial count (2026 General)." }],
    };
    const one = [measure("unofficial")];
    expect(scopedEnv(env, one).caveats[0].text).toBe("This measure's figures are an unofficial count (2026 General).");
  });
});

describe("where an unofficial count was read", () => {
  it("names the results export where the rows say so, else the results site", async () => {
    const { countSource } = await import("../src/components/Elections.tsx");
    expect(countSource([{ read: "results export" }])).toBe("the Secretary of State's results export");
    expect(countSource([{ read: "results site" }, { read: null }])).toBe("the Secretary of State's results site");
  });
});
