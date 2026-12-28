import { describe, expect, it } from "vitest";
import {
  opinionArgs,
  opinionHref,
  opinionLink,
  opinionName,
  opinionSubject,
  statusWords,
} from "../src/routes/Opinions.tsx";
import { byMeasure, laterHref, type Protected } from "../src/routes/VoterProtected.tsx";
import {
  conditionWords,
  dateNote,
  lawsHref,
  repealGroups,
  sessionLawHref,
  type Repeal,
} from "../src/routes/Repeals.tsx";

describe("opinions", () => {
  it("names an opinion by its printed number, a pending request by its own", () => {
    expect(opinionName({ number: "76-17", number_printed: "76-017", node_id: "1", request_number: null })).toBe(
      "76-017",
    );
    expect(opinionName({ number: null, number_printed: null, node_id: null, request_number: "R25-010" })).toBe(
      "Request R25-010",
    );
    expect(opinionHref({ number: null, number_printed: null, request_number: "R25-010" })).toBe("/opinions/R25-010");
  });
  it("drops a catalog label that only repeats the number", () => {
    expect(
      opinionSubject({ title: "Arizona Attorney General Opinion 63-40", number: "63-40", number_printed: "63-40" }),
    ).toBeNull();
    expect(opinionSubject({ title: "76-017", number: "76-17", number_printed: "76-017" })).toBeNull();
    expect(
      opinionSubject({
        title: "School district governing board authority",
        number: "I95-003",
        number_printed: "I95-003",
      }),
    ).toBe("School district governing board authority");
  });
  it("links azag.gov, else the scan, else the archive", () => {
    expect(
      opinionLink({ url: null, azmemory_url: "https://azmemory.azlibrary.gov/nodes/view/1", wayback_url: null })?.label,
    ).toBe("The scan at Arizona Memory");
    expect(opinionLink({ url: null, azmemory_url: null, wayback_url: null })).toBeNull();
  });
  it("says a status the printed number does not", () => {
    expect(statusWords({ status: "withdrawn", number_printed: "22-004 (withdrawn and superseded)" })).toBeNull();
    expect(statusWords({ status: "withdrawn", number_printed: "I20-001" })).toBe("Withdrawn");
  });
  it("looks a typed number up as a number, words as words, and opens on the last few years", () => {
    expect(opinionArgs({ q: "I24-013" }, 2026).args).toMatchObject({ number: "I24-013", query: undefined });
    expect(opinionArgs({ q: "groundwater" }, 2026).args).toMatchObject({ query: "groundwater", number: undefined });
    expect(opinionArgs({}, 2026)).toMatchObject({ asked: false, args: { year_from: 2023 } });
  });
});

const row = (r: Partial<Repeal>): Repeal =>
  ({ section: "1-101", date: null, kind: "repeal", condition: null, citation: "1-101", act_citation: null, subject: null,
     source: "Council", source_url: null, edition: 2025, changed_since: [], undone_by: [], compilation_year: 2026,
     not_listed_in: null, title: 1, heading: null, passed: false, ...r }) as Repeal; // prettier-ignore

describe("scheduled repeals", () => {
  it("links only the plain session-law form", () => {
    expect(sessionLawHref("L21, Ch. 375, sec. 4", 2026)).toBe("/acts/2021/375");
    expect(sessionLawHref("L98, Ch. 4, sec. 16", 2026)).toBe("/acts/1998/4");
    expect(sessionLawHref("L98, 4SS, Ch. 4, sec. 16", 2026)).toBeNull();
    expect(sessionLawHref("L12, Ch. 213, sec. 2, as amended by L15, Ch. 39, sec. 3", 2026)).toBeNull();
    expect(lawsHref("Laws 2026, ch. 18")).toBe("/acts/2026/18");
    // written out (builds after the 2026-12-13 candidate)
    expect(sessionLawHref("Laws 2019, ch. 1, sec. 8", 2026)).toBe("/acts/2019/1");
    expect(sessionLawHref("Laws 2009, 1st S.S., ch. 4, sec. 2", 2026)).toBeNull();
    expect(sessionLawHref("Laws 2012, ch. 213, sec. 2, as amended by Laws 2015, ch. 39, sec. 3", 2026)).toBeNull();
  });
  it("keeps only what a condition adds", () => {
    expect(conditionWords("Conditionally Repealed (no date specified)")).toBeNull();
    expect(conditionWords("Conditionally Repealed (no dated specified)")).toBeNull();
    expect(conditionWords("conditionally repealed; the text gives no date")).toBeNull();
    expect(conditionWords("Conditionally Repealed (not before June 30, 2020)")).toBe("not before June 30, 2020");
  });
  it("groups the coming, the conditional, the undone and the passed", () => {
    const g = repealGroups([
      row({ section: "a", date: "2027-01-01" }),
      row({ section: "b" }),
      row({ section: "c", date: "2027-01-01", undone_by: ["Laws 2026, ch. 18"] }),
      row({ section: "d", date: "2025-01-01", passed: true }),
    ]);
    expect([g.coming, g.conditional, g.undone, g.passed].map((x) => x.map((r) => r.section))).toEqual([
      ["a"],
      ["b"],
      ["c"],
      ["d"],
    ]);
  });
});

const m = (election: number, proposition: number) => ({ election, proposition, kind: null, subject: null });

describe("voter-protected", () => {
  it("links a regular session's act or a measure, not a special session's act", () => {
    expect(
      laterHref({
        text: "",
        year: 2004,
        action: "amended",
        session_law: { year: 2004, chapter: 21, section: "2", special_session: null },
      }),
    ).toBe("/acts/2004/21");
    expect(
      laterHref({
        text: "",
        year: 2004,
        action: "amended",
        session_law: { year: 2004, chapter: 1, section: "2", special_session: "3" },
      }),
    ).toBeNull();
    expect(
      laterHref({
        text: "",
        year: 2024,
        action: "repealed",
        measure: { election: 2024, proposition: 311, section: "2" },
      }),
    ).toBe("/ballot-measures/2024/311");
  });
  it("groups by measure, the newest election first", () => {
    const rows: Protected[] = [
      { section: "1", action: "Added", measure: m(2002, 202), later_action: [] },
      { section: "2", action: "Added", measure: m(2024, 314), later_action: [] },
      { section: "3", action: "Added", measure: m(2002, 202), later_action: [] },
      { section: "3", action: "Added", measure: m(2002, 202), later_action: [] },
      {
        section: "4",
        action: "Added",
        measure: { ...m(2002, 202), election: "2002 $" as unknown as number },
        later_action: [],
      },
    ];
    expect(byMeasure(rows).map((g) => [g.measure.election, g.rows.length])).toEqual([
      [2024, 1],
      [2002, 3],
    ]);
  });
});

describe("opinion notes", () => {
  it("makes a note a sentence and names an Arizona Memory item", async () => {
    const { sentence, alsoAtLabel } = await import("../src/routes/Opinions.tsx");
    expect(sentence("cites an earlier section that had this number: x (or the number is misread)")).toBe(
      "Cites an earlier section that had this number: x (or the number is misread).",
    );
    expect(sentence("Done.")).toBe("Done.");
    expect(alsoAtLabel("https://azmemory.azlibrary.gov/nodes/view/68582")).toBe("item 68582");
    expect(alsoAtLabel("https://example.org/x")).toBe("another copy");
  });
});

describe("highway counsel letters", () => {
  it("names the counsel, not the Attorney General, as the author", async () => {
    const { counselItems, authorWords } = await import("../src/routes/Opinions.tsx");
    const counsel = counselItems([
      { code: "opinion_advisory", text: "x" },
      { code: "opinion_advisory", text: "y", highway_counsel: ["70001", 70002] },
    ]);
    expect([...counsel]).toEqual(["70001", "70002"]);
    expect(authorWords({ attorney_general: "K. Berry Peterson", node_id: "70002" }, counsel)).toBe(
      "By H. A. Elliott, special counsel to the Highway Department, in Attorney General K. Berry Peterson's time",
    );
    expect(authorWords({ attorney_general: "K. Berry Peterson", node_id: "1" }, counsel)).toBe(
      "By Attorney General K. Berry Peterson",
    );
  });
});

describe("a scheduled repeal's date cell", () => {
  it("marks Council's date doubtful where a later act changed the section that sets it", () => {
    expect(
      dateNote(
        row({
          date: "2027-01-01",
          changed_since: ["Laws 2026, ch. 134"],
          printed_date: "2032-01-01",
          compilation_year: 2026,
        }),
      ),
    ).toEqual({
      doubtful: true,
      words: [
        "Council's date, from before Laws 2026, ch. 134; it may have moved",
        "The 2026 compilation prints Jan 1, 2032",
      ],
    });
    expect(dateNote(row({ date: "2028-04-01", changed_since: ["Laws 2026, ch. 131"] }))?.words).toEqual([
      "Council's date, from before Laws 2026, ch. 131; it may have moved",
    ]);
  });
  it("marks a cancelled repeal's date, and leaves a date an act states alone", () => {
    expect(
      dateNote(row({ date: "2027-01-01", undone_by: ["Laws 2026, ch. 18"], changed_since: ["Laws 2026, ch. 18"] })),
    ).toEqual({
      doubtful: false,
      words: ["Cancelled"],
    });
    expect(
      dateNote(row({ date: "2031-04-01", council_date: "2027-04-01", changed_since: ["Laws 2026, ch. 131"] })),
    ).toBeNull();
    expect(dateNote(row({ date: "2027-01-01" }))).toBeNull();
  });
});
