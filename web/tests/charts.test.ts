import { describe, expect, it } from "vitest";
import { leanLabel, leanSteps } from "../src/components/Chart.tsx";
import { majorityWords, voteFinding } from "../src/components/Hemicycle.tsx";
import { marginHeadline, offLineWords, raceLean } from "../src/components/Margins.tsx";
import { measuresHeadline } from "../src/components/MeasuresPlot.tsx";
import { controlHeadline, controlSince } from "../src/components/PartyControl.tsx";
import { changeWords, replacementWords, rosterNote, successorNote } from "../src/routes/Session.tsx";
import type { Candidate, Race } from "../src/components/Elections.tsx";
import type { Measure } from "../src/components/Measures.tsx";

const cand = (party: string, votes: number | null, extra: Partial<Candidate> = {}): Candidate => ({
  election: "2024 General",
  election_year: 2024,
  office: "State Senator",
  district: 1,
  party,
  candidate: party,
  write_in: false,
  winner: false,
  votes,
  counties: {},
  checked: true,
  checks: null,
  page: null,
  read: null,
  source_url: null,
  member_id: null,
  ...extra,
});
const race = (district: number, cs: Candidate[]): Race => ({
  key: `k${district}`,
  election: "2024 General",
  year: 2024,
  office: "State Senator",
  district,
  party: null,
  candidates: cs,
  total: cs.reduce((a, c) => a + (c.votes ?? 0), 0),
});

const row = (year: number, D: number, R: number) => ({
  r: { slug: `s${year}`, year, legislature: (year - 1911) / 2, session: "" },
  counts: { D, R },
  share: (100 * R) / (D + R),
  doubtful: false,
});
const m = (passed: boolean | null, election: string) =>
  ({ passed, election, year: 2000, number: 1, yes: 1, no: 1 }) as unknown as Measure;

describe("chart words", () => {
  it("writes a margin as R+ or D+, and steps the axis to clean bounds", () => {
    expect(leanLabel(12.34)).toBe("R+12.3");
    expect(leanLabel(-4)).toBe("D+4.0");
    expect(leanLabel(0.01)).toBe("even");
    expect(leanSteps(33)).toEqual({ top: 40, ticks: [-40, -20, 0, 20, 40] });
    expect(leanSteps(12).top).toBe(20);
  });

  it("places a race by the two parties' average vote per candidate, and leaves one-party races off the line", () => {
    expect(raceLean(race(1, [cand("REP", 60), cand("DEM", 40)])).lean).toBeCloseTo(20);
    // two Republicans averaging 50 against one Democrat with 50: even
    expect(raceLean(race(2, [cand("REP", 60), cand("REP", 40), cand("DEM", 50)])).lean).toBeCloseTo(0);
    const lone = raceLean(race(3, [cand("REP", 60), cand("LBT", 10)]));
    expect(lone).toMatchObject({ lean: null, missing: "DEM" });
    expect(raceLean(race(4, [cand("REP", null), cand("DEM", 40)]))).toMatchObject({ lean: null, missing: null });
    const leans = [
      raceLean(race(1, [cand("REP", 51), cand("DEM", 49)])),
      raceLean(race(2, [cand("REP", 70), cand("DEM", 30)])),
      lone,
    ];
    expect(marginHeadline(leans, "State Senator")).toBe(
      "1 of 2 contested Senate races was within 5 points; the closest, district 1, was R+2.0.",
    );
    expect(offLineWords(leans)).toBe("Not on the line: 1 with no Democrat on the ballot.");
  });

  it("gives no majority from a roster that lists more people than seats, or too few to tell", () => {
    // the 2023 House: 65 listed for 60 seats, later successors among them, which tipped the count to the wrong party
    expect(
      majorityWords(
        [
          ["D", 34],
          ["R", 31],
        ],
        "House",
        false,
        60,
      ),
    ).toBe("The roster lists 65 people for 60 seats, so which party had the House's majority is not given here.");
    // 28 of 30 listed: 15 is not a majority of 30, so the two missing could tie it
    expect(
      majorityWords(
        [
          ["D", 13],
          ["R", 15],
        ],
        "Senate",
        false,
        30,
      ),
    ).toBe(
      "The roster lists 28 of the 30 members, too few to tell, so which party had the Senate's majority is not given here.",
    );
    // 16 of 30 is a majority whoever the missing two were
    expect(
      majorityWords(
        [
          ["D", 12],
          ["R", 16],
        ],
        "Senate",
        false,
        30,
      ),
    ).toBe("Republicans had a majority, 16 to 12.");
  });

  it("says who has the majority, and how a roll call split by party", () => {
    expect(
      majorityWords(
        [
          ["D", 13],
          ["R", 17],
        ],
        "Senate",
        false,
      ),
    ).toBe("Republicans had a majority, 17 to 13.");
    expect(
      majorityWords(
        [
          ["D", 15],
          ["R", 15],
        ],
        "Senate",
        true,
      ),
    ).toBe("The Senate is tied, 15 to 15.");
    expect(
      voteFinding([
        ["D", { yes: 0, no: 13, other: 0 }],
        ["R", { yes: 17, no: 0, other: 1 }],
      ]),
    ).toBe("A party-line vote: every Republican who voted said yes, every Democrat no.");
    expect(
      voteFinding([
        ["D", { yes: 9, no: 4, other: 0 }],
        ["R", { yes: 16, no: 1, other: 0 }],
      ]),
    ).toBe("Both parties voted mostly yes: Republicans 16 to 1, Democrats 9 to 4.");
  });

  it("names the party in control and since when, and the measures passed", () => {
    const senate = [row(1989, 17, 13), row(1991, 17, 13), row(1993, 12, 18), row(1995, 11, 19)];
    const house = [row(1965, 40, 20), row(1967, 27, 33), row(1995, 22, 38)];
    expect(controlSince(senate)).toEqual({ party: "R", since: 1993 });
    expect(controlHeadline(senate, house)).toBe(
      "Republicans have held the House since 1967 and the Senate since 1993.",
    );
    expect(measuresHeadline([m(true, "1914 General"), m(false, "2000 General"), m(null, "2000 General")])).toBe(
      "Voters passed 1 of the 2 measures with a recorded result since 1914 (50%).",
    );
    expect(
      replacementWords(
        { name: "Debbie Lesko", partial_term: { replaced_by: "Rick Gray" } },
        { partial_term: { note: "Sworn in January 19, 2018 to replace Debbie Lesko who resigned January 8, 2018" } },
      ),
    ).toBe("Debbie Lesko (resigned January 8, 2018), then Rick Gray (sworn in January 19, 2018)");
    expect(
      replacementWords(
        { name: "Don Shooter", partial_term: { replaced_by: "Tim Dunn" } },
        {
          partial_term: {
            note: "Sworn in February 12, 2018 to replace Representative Don Shooter who was expelled by HR 2003 on February 1, 2018.",
          },
        },
      ),
    ).toBe("Don Shooter (expelled by HR 2003 on February 1, 2018), then Tim Dunn (sworn in February 12, 2018)");
    // an OCR'd "Swommn in", and a predecessor of the same surname
    expect(
      replacementWords(
        { name: "Chester Crandell", partial_term: { replaced_by: "Alice Crandell" } },
        {
          partial_term: {
            note: "Swommn in September 24, 2014 to replace Senator Chester Crandell who died on August 4, 2014.",
          },
        },
      ),
    ).toBe("Chester Crandell (died on August 4, 2014), then Alice Crandell (sworn in September 24, 2014)");
    // the reason from the member's own note, where the successor's gives none
    expect(
      replacementWords(
        {
          name: "Mark DeSimone",
          note: "Resigned on July 24, 2008",
          partial_term: { replaced_by: "David Funkhouser III" },
        },
        { partial_term: { note: "Sworn in on August 26, 2008 to replace Representative DeSimone" } },
      ),
    ).toBe("Mark DeSimone (resigned on July 24, 2008), then David Funkhouser III (sworn in on August 26, 2008)");
  });

  it("names a change with no other member paired", () => {
    expect(
      changeWords({
        name: "Jake Flake",
        partial_term: { note: "Senator Jake Flake passed away on June 8, 2008." },
      }),
    ).toBe("Jake Flake left (passed away on June 8, 2008)");
    expect(changeWords({ name: "Andrea Dalessandro", partial_term: { note: "moved to the senate mid-term" } })).toBe(
      "Andrea Dalessandro left (moved to the senate mid-term)",
    );
    expect(
      changeWords({
        name: "David Funkhouser III",
        partial_term: { joined_mid_term: true, note: "Sworn in on August 26, 2008 to replace Representative DeSimone" },
      }),
    ).toBe("David Funkhouser III joined (sworn in on August 26, 2008 to replace Representative DeSimone)");
  });
});

describe("a seat that changed hands", () => {
  it("pairs the members, unless the successor's note names someone else", () => {
    expect(
      replacementWords(
        { name: "Russell Pearce", partial_term: { replaced_by: "Jerry Lewis" } },
        { partial_term: { note: "Sworn in on 11/22/2011" } },
      ),
    ).toBe("Russell Pearce, then Jerry Lewis (sworn in on 11/22/2011)");
    expect(
      replacementWords(
        { name: "Darin Mitchell", partial_term: { replaced_by: "Tim Dunn" } },
        { partial_term: { note: "Sworn in February 12, 2018 to replace Representative Don Shooter." } },
      ),
    ).toBe(
      "Darin Mitchell left, and Tim Dunn joined (sworn in February 12, 2018 to replace Representative Don Shooter); the note names another member as the one replaced",
    );
    expect(
      replacementWords(
        { name: "Debbie Lesko", partial_term: { replaced_by: "Rick Gray" } },
        { partial_term: { note: "Sworn in January 19, 2018 to replace Debbie Lesko who resigned January 8, 2018" } },
      ),
    ).toBe("Debbie Lesko (resigned January 8, 2018), then Rick Gray (sworn in January 19, 2018)");
    expect(
      replacementWords(
        { name: "Don Shooter", partial_term: { replaced_by: "Tim Dunn" } },
        {
          partial_term: {
            note: "Sworn in February 12, 2018 to replace Representative Don Shooter who was expelled by HR 2003 on February 1, 2018.",
          },
        },
      ),
    ).toBe("Don Shooter (expelled by HR 2003 on February 1, 2018), then Tim Dunn (sworn in February 12, 2018)");
    // an OCR'd "Swommn in", and a predecessor of the same surname
    expect(
      replacementWords(
        { name: "Chester Crandell", partial_term: { replaced_by: "Alice Crandell" } },
        {
          partial_term: {
            note: "Swommn in September 24, 2014 to replace Senator Chester Crandell who died on August 4, 2014.",
          },
        },
      ),
    ).toBe("Chester Crandell (died on August 4, 2014), then Alice Crandell (sworn in September 24, 2014)");
    // the reason from the member's own note, where the successor's gives none
    expect(
      replacementWords(
        {
          name: "Mark DeSimone",
          note: "Resigned on July 24, 2008",
          partial_term: { replaced_by: "David Funkhouser III" },
        },
        { partial_term: { note: "Sworn in on August 26, 2008 to replace Representative DeSimone" } },
      ),
    ).toBe("Mark DeSimone (resigned on July 24, 2008), then David Funkhouser III (sworn in on August 26, 2008)");
  });

  it("names a change with no other member paired", () => {
    expect(
      changeWords({
        name: "Jake Flake",
        partial_term: { note: "Senator Jake Flake passed away on June 8, 2008." },
      }),
    ).toBe("Jake Flake left (passed away on June 8, 2008)");
    expect(changeWords({ name: "Andrea Dalessandro", partial_term: { note: "moved to the senate mid-term" } })).toBe(
      "Andrea Dalessandro left (moved to the senate mid-term)",
    );
    expect(
      changeWords({
        name: "David Funkhouser III",
        partial_term: { joined_mid_term: true, note: "Sworn in on August 26, 2008 to replace Representative DeSimone" },
      }),
    ).toBe("David Funkhouser III joined (sworn in on August 26, 2008 to replace Representative DeSimone)");
  });
});

describe("a roster's note", () => {
  it("drops the short half that the sentence repeats, and spells the dates left", () => {
    expect(rosterNote("Resigned 2/1/24; Amish Shah resigned on February 1, 2024.")).toBe(
      "Amish Shah resigned on February 1, 2024.",
    );
    expect(
      rosterNote(
        "Appointed 1/31/24 Resigned 3/19/24; Jevin D. Hodge was appointed by the Maricopa County Board of Supervisors on January 31, 2024, to fill the vacancy in Legislative District 8, and resigned on March 19, 2024.",
      ),
    ).toBe(
      "Jevin D. Hodge was appointed by the Maricopa County Board of Supervisors on January 31, 2024, to fill the vacancy in Legislative District 8, and resigned on March 19, 2024.",
    );
    expect(
      rosterNote("expelled 2/1/2018; Don Shooter was expelled on February 1, 2018 by House Resolution 2003."),
    ).toBe("Don Shooter was expelled on February 1, 2018 by House Resolution 2003.");
    expect(rosterNote("Resigned 1/5/2012")).toBe("Resigned Jan 5, 2012");
    expect(rosterNote("Democratic Whip; Resigned 6/30/24")).toBe("Democratic Whip; Resigned Jun 30, 2024");
    // the roster's date after a short one, said once with its year
    expect(rosterNote("Resigned on 3/2 to run for Congress (2026-03-02)")).toBe(
      "Resigned on Mar 2, 2026 to run for Congress",
    );
    expect(rosterNote("Resigned on 4/17 with no reason given (2026-04-17)")).toBe(
      "Resigned on Apr 17, 2026 with no reason given",
    );
    // the change's words after the roster's (48th Legislature on): the repeat said once, the successor kept
    expect(rosterNote("Expelled 4/12/23; expelled 2023-04-12; succeeded by Julie Willoughby")).toBe(
      "Expelled Apr 12, 2023; succeeded by Julie Willoughby",
    );
    expect(rosterNote("Deceased 3/5/19; died 2019-03-05")).toBe("Deceased Mar 5, 2019");
    expect(rosterNote("Resigned 2/1/24; resigned 2024-02-03")).toBe("Resigned Feb 1, 2024; resigned Feb 3, 2024");
  });
});

import { offChartWords } from "../src/components/MeasuresPlot.tsx";

describe("what the measures chart leaves out", () => {
  it("tells measures still being counted apart from those not read", () => {
    expect(offChartWords(3, 8)).toBe(
      "Not on the chart: 3 measures whose yes and no counts, or whose result, are not read; and 8 measures still being counted, with no result until the canvass.",
    );
    expect(offChartWords(1, 0)).toBe(
      "Not on the chart: 1 measure whose yes and no counts, or whose result, are not read.",
    );
    expect(offChartWords(0, 0)).toBeNull();
  });
});

describe("a successor's note, said once", () => {
  it("keeps a bracket naming two journals whole", () => {
    expect(
      successorNote(
        "appointed to succeed Lela Alston (resigned; the 2021 Senate journal; the 2022 House journal gives 2021-10-20); seated 2021-10-26 (the 2021 Senate journal; the 2022 House journal gives Aaron Liberman)",
        "Lela Alston",
      ),
    ).toBe("appointed; seated 2021-10-26 (the 2021 Senate journal; the 2022 House journal gives Aaron Liberman)");
    expect(rosterNote("Resigned 3/14/14 (the 2014 House journal; the 2014 Senate journal gives 2014-03-14)")).toBe(
      "Resigned Mar 14, 2014 (the 2014 House journal; the 2014 Senate journal gives Mar 14, 2014)",
    );
  });
  const lesko = { name: "Debbie Lesko", partial_term: { replaced_by: "Frank Carroll" } };
  it("drops the index's 'to succeed' where the roster's 'to replace' says it", () => {
    expect(
      replacementWords(lesko, {
        partial_term: {
          note: "Sworn in January 19, 2018 to replace Debbie Lesko who resigned January 8, 2018.; to succeed Debbie Lesko (resigned 2018-01-08)",
        },
      }),
    ).toBe("Debbie Lesko (resigned January 8, 2018), then Frank Carroll (sworn in January 19, 2018)");
  });
  it("drops 'to succeed' the member just named, and puts dates in words", () => {
    expect(
      replacementWords(
        { name: "W. G. Rosenbaum", partial_term: { replaced_by: "Mrs. W. G. Rosenbaum" } },
        { partial_term: { note: "appointed to succeed W. G. Rosenbaum" } },
      ),
    ).toBe("W. G. Rosenbaum, then Mrs. W. G. Rosenbaum (appointed)");
    // the next build's notes as the index gives them
    expect(
      replacementWords(
        { name: "W. G. Rosenbaum", partial_term: { replaced_by: "Mrs. W. G. Rosenbaum" } },
        { partial_term: { note: "appointed to succeed W. G. Rosenbaum (died); seated 1949-01-17" } },
      ),
    ).toBe("W. G. Rosenbaum (died), then Mrs. W. G. Rosenbaum (appointed; seated Jan 17, 1949)");
    expect(
      replacementWords(
        { name: "Tony Navarrete", partial_term: { replaced_by: "Raquel Terán" } },
        { partial_term: { note: "appointed to succeed Tony Navarrete (resigned); seated 2021-09-19" } },
      ),
    ).toBe("Tony Navarrete (resigned), then Raquel Terán (appointed; seated Sep 19, 2021)");
    expect(
      changeWords({
        name: "Mrs. Weldon Bailey",
        partial_term: { joined_mid_term: true, note: "appointed 1955-02-01; resigned 1955-03-10" },
      }),
    ).toBe("Mrs. Weldon Bailey joined (appointed Feb 1, 1955; resigned Mar 10, 1955)");
  });
});
