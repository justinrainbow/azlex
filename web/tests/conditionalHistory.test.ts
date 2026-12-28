// A conditional change's date and what gives it, a condition that failed or was met, an amendment that takes effect
// with a later add, and a section no compilation holds under its number (get_section_history, builds after
// v2026.12.08). Examples are real rows of v2026.12.08 as the proposed tool reads them.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import {
  EventRow,
  effectiveSourceWords,
  shownByWords,
  takesEffectWithWords,
  eraSnapshotWords,
  undoneWords,
  retroactiveOverWords,
  type Event,
} from "../src/routes/Section.tsx";
import { caveatLabel, kind } from "../src/components/Envelope.tsx";
import { keyedLawsWords } from "../src/components/Text.tsx";
import { basisWords } from "../src/routes/Act.tsx";
import { basisFieldWords } from "../src/format.ts";

const ev = (e: Partial<Event>): Event =>
  ({ session_slug: "2021-55th-1r", year: 2021, chapter: "265", bill: null, act_section: "1", action: "amend",
     new_number: null, confidence: "high", effective: null, effective_kind: "conditional", uncertain: 1,
     clause: null, subject: null, ...e }) as Event; // prettier-ignore

const row = (e: Partial<Event>) =>
  renderToStaticMarkup(
    createElement(MemoryRouter, null, createElement("ul", null, createElement(EventRow, { e: ev(e) }))),
  )
    .replace(/<[^>]+>/g, "")
    .replace(/&#x27;/g, "'");

describe("a conditional change's date", () => {
  it("states a sourced date as the date, with its source (8-323, 1997 ch. 220)", () => {
    const t = row({
      effective: "1998-07-01",
      effective_source: "the act's own effective-date clause, whose condition was met",
      condition_met: "House Bill 2255 became law as Laws 1997, ch. 222",
    });
    expect(t).toContain("effective Jul 1, 1998, on a condition");
    expect(t).not.toContain("not before");
    expect(t).toContain(
      "Date from the act's own effective-date clause, whose condition was met: House Bill 2255 became law as Laws 1997, ch. 222.",
    );
    expect(t).not.toContain("Condition met");
  });
  it("says a source that is the met condition once (15-711.01)", () => {
    const met = "House Bill 2035 became law as Laws 2021, ch. 415";
    const t = row({ effective: "2021-09-29", effective_source: met, condition_met: met });
    expect(t).toContain("Condition met: House Bill 2035 became law as Laws 2021, ch. 415.");
    expect(t).not.toContain("Date from House Bill");
  });
  it("gives a sourced day on an unsettled condition as the earliest, not the day (11-584, 2003 ch. 15 § 2)", () => {
    const t = row({
      year: 2003,
      chapter: "15",
      act_section: "2",
      effective: "2003-10-01",
      effective_source: "the act's own effective-date clause, on a condition the index does not settle",
    });
    expect(t).toContain("effective on a condition, not before Oct 1, 2003");
    expect(t).not.toContain("effective Oct 1, 2003, on a condition");
    expect(t).toContain("Date from the act's own effective-date clause, on a condition the index does not settle.");
    // a sourced day not left uncertain is the day
    expect(
      row({
        effective: "2003-10-01",
        effective_source: "Legislative Council's Table of Sections Affected: G",
        uncertain: 0,
      }),
    ).toContain("effective Oct 1, 2003, on a condition");
  });
  it("prints the index's note on a row that is no version repeal, before the act's words (20-1725, 1990 ch. 57 § 6)", () => {
    const note =
      "Laws 1990, ch. 57, sec. 6 repeals Laws 1979, ch. 149, sec. 10, the session-law section that added this section, and names no section of the statutes; whether this section was repealed with it, and from what day, the words do not say.";
    const t = row({
      year: 1990,
      chapter: "57",
      act_section: "6",
      action: "repeal",
      effective: "1990-09-27",
      effective_kind: "general",
      uncertain: 1,
      basis: "repealed with Laws 1979, ch. 149, sec. 10, which added it",
      clause: "Laws 1979, chapter 149, section 10 is repealed.",
      note,
    });
    expect(t).toContain("effective Sep 27, 1990uncertain");
    expect(t).toContain(`uncertain${note}Laws 1979, chapter 149, section 10 is repealed.`);
    expect(t).not.toContain("say..");
    // a note with no closing stop gets one
    expect(row({ note: "the index's words" })).toContain("The index's words.");
  });
  it("puts Council's code in words", () => {
    expect(effectiveSourceWords("Legislative Council's Table of Sections Affected: G")).toBe(
      "Legislative Council's table marks it effective on the general date.",
    );
  });
  it("gives no date where nothing dates it, and names a met condition (38-818)", () => {
    const t = row({ action: "repeal", condition_met: "the voters approved Proposition 125 (2018 General)" });
    expect(t).toContain("effective on a condition");
    expect(t).toContain("Condition met: the voters approved Proposition 125 (2018 General).");
  });
  it("marks a failed condition as never in effect, with the reason (36-2939, 2021 ch. 265 sec. 1)", () => {
    const t = row({
      condition_failed: "This change never took effect: House Bill 2521 became law as Laws 2021, ch. 86.",
    });
    expect(t).toContain("never took effect");
    expect(t).toContain("House Bill 2521 became law as Laws 2021, ch. 86.");
    expect(t).not.toContain("effective on a condition");
    expect(t).not.toContain("uncertain");
  });
});

describe("an amendment that takes effect with a later add (15-1071)", () => {
  it("names the add and its date", () => {
    const w = { act: "Laws 1997, ch. 4", act_section: "8", action: "add", effective: "1997-07-21" };
    expect(takesEffectWithWords(w)).toBe("takes effect with Laws 1997, ch. 4, § 8's add, effective Jul 21, 1997");
    const t = row({ effective: "1997-07-01", effective_kind: "stated", uncertain: 0, takes_effect_with: w });
    expect(t).toContain("effective Jul 1, 1997");
    expect(t).toContain("takes effect with Laws 1997, ch. 4, § 8's add, effective Jul 21, 1997");
  });
  it("leaves out what the tool does not give", () => {
    expect(takesEffectWithWords({ act: "Laws 1997, ch. 4", act_section: null, action: "add", effective: null })).toBe(
      "takes effect with Laws 1997, ch. 4's add",
    );
  });
});

describe("removed_unrecorded", () => {
  it("is a warning, labelled by what it means, hedged where the text hedges", () => {
    const plain = { code: "removed_unrecorded", text: "… it is not in force under this number." };
    const hedged = { code: "removed_unrecorded", text: "… it is probably not in force under this number." };
    expect(kind(plain)).toBe("warn");
    expect(caveatLabel(plain)).toBe("Not in force under this number");
    expect(caveatLabel(hedged)).toBe("Probably not in force under this number");
  });
});

describe("condition_settled", () => {
  it("is a note, labelled in words", () => {
    const c = {
      code: "condition_settled",
      text: "The act waited on a condition, now met. In force November 27, 1970, the day the condition was met.",
    };
    expect(kind(c)).toBe("note");
    expect(caveatLabel(c)).toBe("In force once its condition was met");
  });
});

describe("never_took_effect, a repeal cancelled before its date", () => {
  it("is labelled as cancelled where only repeals were undone, and as never in force where amendments were", () => {
    const end =
      " A cancelled scheduled repeal can be enacted again elsewhere, sometimes by the cancelling act itself; this history does not follow it.";
    const repeals = {
      code: "never_took_effect",
      text: `Laws 1988, ch. 239 (HB2019), sec. 4 (repeal, to take effect 1999-01-01) was repealed by Laws 1991, ch. 8 (HB2198), in effect 1991-09-21: that change did not take effect under that provision.${end}`,
    };
    const mixed = {
      code: "never_took_effect",
      text: `…: those changes never took effect, the repeals among them under their own provisions.${end}`,
    };
    const amends = { code: "never_took_effect", text: "…: that change never took effect." };
    expect(caveatLabel(repeals)).toBe("Cancelled before its date");
    expect(caveatLabel(mixed)).toBe("Never took effect");
    expect(caveatLabel(amends)).toBe("Never took effect");
  });
});

describe("the history's order", () => {
  it("reads newest first within a year as across years, keeping the tool's order turned over (42-683)", async () => {
    const { timelineRows } = await import("../src/routes/Section.tsx");
    const events = [
      { year: 1994, id: "1994 ch. 102" },
      { year: 1995, id: "ch. 294 § 8 repeal" },
      { year: 1995, id: "ch. 241 § 43 repeal" },
      { year: 1995, id: "ch. 241 § 42 amend" },
    ];
    const rows = timelineRows(events, [{ compilation_year: 1995 }]);
    expect(rows.map((r) => ("e" in r && r.e ? r.e.id : `compiled ${r.year}`))).toEqual([
      "compiled 1995",
      "ch. 241 § 42 amend",
      "ch. 241 § 43 repeal",
      "ch. 294 § 8 repeal",
      "1994 ch. 102",
    ]);
  });
});

describe("an earlier section's order", () => {
  it("turns the tool's order over within a year too, as the main history does, and leaves out mentions", async () => {
    const { earlierRows } = await import("../src/routes/Section.tsx");
    const events = [
      { year: 1960, action: "add", id: "1960 add" },
      { year: 1975, action: "add", id: "1975 ch. 1 add" },
      { year: 1975, action: "amend", id: "1975 ch. 1 amend" },
      { year: 1975, action: "mention", id: "1975 mention" },
      { year: 1981, action: "repeal", id: "1981 repeal" },
    ];
    expect(earlierRows(events).map((e) => e.id)).toEqual([
      "1981 repeal",
      "1975 ch. 1 amend",
      "1975 ch. 1 add",
      "1960 add",
    ]);
  });
});

describe("a delayed repeal moved, unread or undone", () => {
  const by = { session_slug: "2025-57th-1r", year: 2025, chapter: "229", act_section: "3", act_id: 1 };
  it("31-291: the date as amended, moved from the date as enacted", () => {
    const t = row({
      action: "repeal",
      effective: "2029-07-01",
      effective_kind: "stated",
      uncertain: 0,
      effective_as_enacted: "2026-07-01",
      amended_by: by,
      effective_as_amended: { date: "2029-07-01", kind: "stated" },
    });
    expect(t).toContain("effective Jul 1, 2029; moved from Jul 1, 2026 by Laws 2025, ch. 229, § 3");
    expect(t).not.toContain("the date the act states");
  });
  it("41-608.04: an amended date not read gives the date last read", () => {
    const t = row({
      action: "repeal",
      effective_kind: "stated",
      effective_last_read: "2027-01-01",
      effective_as_enacted: "2014-01-01",
      amended_by: { ...by, year: 2026, chapter: "134" },
      effective_as_amended: { date: null, kind: null },
    });
    expect(t).toContain("effective date not known; last read as Jan 1, 2027");
    expect(t).toContain("with a date not read");
    expect(t).not.toContain("moved from");
    expect(t).not.toContain("the date the act states");
  });
  it("a repeal undone before its date, or struck from its act", () => {
    const t = row({
      action: "repeal",
      effective: "2014-01-01",
      effective_kind: "stated",
      uncertain: 0,
      never_took_effect: { by: "Laws 2013, ch. 168 (SB1417)", effective: "2013-09-13" },
      applies_from: "1997-07-01",
    });
    expect(t).not.toContain("retroactive");
    expect(t).toContain("cancelled before its date");
    expect(t).not.toContain("never took effect");
    expect(t).toContain("Set for Jan 1, 2014; Laws 2013, ch. 168 (SB1417) repealed it first, in effect Sep 13, 2013.");
    expect(t).not.toContain("effective Jan 1, 2014");
    expect(
      row({
        action: "repeal",
        effective: null,
        never_took_effect: { by: "Laws 2003, ch. 55", effective: null, struck: true },
      }),
    ).toContain("Laws 2003, ch. 55 struck it from its act first.");
  });
});

describe("how an earlier section is told apart", () => {
  it("words each value, the compilation's year included", () => {
    expect(shownByWords("snapshot headings")).toBe("Told apart by the compiled text's heading.");
    expect(
      shownByWords("a later add by another act, no removal read, the number absent from the 1956 compilation"),
    ).toBe(
      "Told apart by a later act that adds the number again, after the 1956 compilation shows it gone; no act read removes the earlier section.",
    );
    expect(shownByWords("the removal, then the number absent from the 1939 compilation")).toBe(
      "Told apart by the act that removes it, and the 1939 compilation, which no longer holds the number.",
    );
    expect(shownByWords("an older section met only at its end")).toBe(
      "Told apart by the act that removes it: the act that added it is not read.",
    );
    expect(shownByWords("the removal, then only an add that never took effect")).toBe(
      "Told apart by the act that removes it: the only add after it never took effect.",
    );
    expect(shownByWords("an add repealed before it took effect")).toBe(
      "Told apart by the repeal of its add before the add took effect.",
    );
    expect(shownByWords("an add the voters rejected")).toBe(
      "Told apart by the vote that rejected the measure adding it.",
    );
    expect(shownByWords("a move the voters rejected")).toBe(
      "Told apart by the vote that rejected the act moving it here.",
    );
    expect(shownByWords("a move repealed before it took effect")).toBe(
      "Told apart by the repeal of the move before the move took effect.",
    );
    expect(shownByWords("something new")).toBeNull();
    expect(shownByWords(null)).toBeNull();
  });
});

describe("why a change never took effect", () => {
  it("says a later act set another date, repealed it or struck it", () => {
    const at = "Laws 2018, ch. 63, sec. 2";
    expect(
      undoneWords({ effective: "2019-01-01", never_took_effect: { by: at, effective: "2018-08-03", replaced: true } }),
    ).toBe("Set for Jan 1, 2019; Laws 2018, ch. 63, sec. 2 set another date for it first, in effect Aug 3, 2018.");
    expect(undoneWords({ effective: null, never_took_effect: { by: at, effective: null } })).toBe(
      "Laws 2018, ch. 63, sec. 2 repealed it first.",
    );
  });
  it("says the change went with the version it amended", () => {
    const n = { by: "Laws 2014, ch. 245 (SB1301)", effective: "2014-07-24", follows: "Laws 2013, ch. 255, sec. 2" };
    expect(undoneWords({ effective: "2015-01-01", never_took_effect: n })).toBe(
      "Set for Jan 1, 2015; it amended the version of Laws 2013, ch. 255, sec. 2, which Laws 2014, ch. 245 (SB1301) repealed first, in effect Jul 24, 2014.",
    );
    expect(
      undoneWords({ effective: null, never_took_effect: { ...n, by: "Laws 1998, 3rd S.S., ch. 1", effective: null } }),
    ).toBe(
      "It amended the version of Laws 2013, ch. 255, sec. 2, which Laws 1998, 3rd Special Session, ch. 1 repealed first.",
    );
  });
});

describe("the compilations that show an earlier section", () => {
  it("lists them in a sentence", () => {
    expect(eraSnapshotWords([{ compilation_year: 1997 }])).toBe("In the 1997 compilation.");
    expect(
      eraSnapshotWords([
        { compilation_year: 1999 },
        { compilation_year: 1997 },
        { compilation_year: 1998 },
        { compilation_year: 1997 },
      ]),
    ).toBe("In the 1997 to 1999 compilations.");
    expect(
      eraSnapshotWords([
        { compilation_year: 1997 },
        { compilation_year: 1998 },
        { compilation_year: 1999 },
        { compilation_year: 2000 },
        { compilation_year: 2003 },
      ]),
    ).toBe("In the 1997 to 2000 and 2003 compilations.");
    expect(eraSnapshotWords([])).toBeNull();
    expect(eraSnapshotWords(undefined)).toBeNull();
    expect(eraSnapshotWords([{ compilation_year: null }])).toBeNull();
  });
});

describe("a measure named in an earlier section's note", () => {
  it("names a proposition or resolution, not its key", () => {
    expect(
      keyedLawsWords(
        "Laws 2017, ch. PROP-205 would have added 36-2851, but the voters rejected it; these entries concern that proposed section, which never became law.",
      ),
    ).toBe(
      "Proposition 205 (Laws 2017) would have added 36-2851, but the voters rejected it; these entries concern that proposed section, which never became law.",
    );
    expect(
      keyedLawsWords(
        "Laws 1984, ch. SCR-1001 would have added 36-3206, but the voters rejected it (1984 General, Proposition 302)",
      ),
    ).toBe(
      "Senate Concurrent Resolution 1001 (1984) would have added 36-3206, but the voters rejected it (1984 General, Proposition 302)",
    );
    expect(
      keyedLawsWords(
        "Laws 1968, 4th S.S., ch. 6 repealed an older 23-1061, whose adding act is not read, and added a new one; these entries concern the older section.",
      ),
    ).toBe(
      "Laws 1968, 4th Special Session, ch. 6 repealed an older 23-1061, whose adding act is not read, and added a new one; these entries concern the older section.",
    );
    expect(keyedLawsWords("Before Laws 1997, 2nd S.S., ch. 4 renumbered 8-283.01 to 8-419")).toBe(
      "Before Laws 1997, 2nd Special Session, ch. 4 renumbered 8-283.01 to 8-419",
    );
    expect(keyedLawsWords("Laws 1975, ch. 169 repealed this 20-1001")).toBe("Laws 1975, ch. 169 repealed this 20-1001");
  });
});

describe("basis notes without column names", () => {
  it("words applies_from and new_number", () => {
    expect(basisWords(`applies_from from the act's own clause, sec. 2: "This act is effective retroactively"`)).toBe(
      `the day it applies from, from the act's own clause, sec. 2: "This act is effective retroactively"`,
    );
    expect(basisWords("new_number read as 73-7409; the quoted heading reads 13-1409")).toBe(
      "the new number read as 73-7409; the quoted heading reads 13-1409",
    );
    expect(basisFieldWords("the new number read as 73-7409")).toBe("the new number read as 73-7409");
  });
});

describe("a day a later change reaches back over", () => {
  const add = ev({
    year: 2016,
    chapter: "242",
    act_section: "2",
    action: "add",
    effective: "2016-08-06",
    applies_from: "2016-07-01",
  });
  it("says the law for a day inside the overlap was changed retroactively", () => {
    expect(retroactiveOverWords([add], "2016-07-15")).toBe(
      "Laws 2016, ch. 242, § 2 (added, in force Aug 6, 2016) applies back to Jul 1, 2016: the text shown is the law as it stood on Jul 15, 2016, which that change later altered retroactively.",
    );
  });
  it("is silent outside the overlap, for a year, or for a change that never took effect", () => {
    expect(retroactiveOverWords([add], "2016-06-30")).toBeNull();
    expect(retroactiveOverWords([add], "2016-08-06")).toBeNull();
    expect(retroactiveOverWords([add], "2016")).toBeNull();
    expect(
      retroactiveOverWords([{ ...add, never_took_effect: { by: "x", effective: null } }], "2016-07-15"),
    ).toBeNull();
  });
});

describe("a change that never took effect (42-2003)", () => {
  it("names a referred act's rejection once", () => {
    const t = row({
      year: 2017, chapter: "139", effective_kind: "rejected", uncertain: 0,
      referred_as: { proposition: 305, printed_in: 2019, election: "2018 General", yes: 790608, no: 1457070, passed: false },
    } as Partial<Event>); // prettier-ignore
    expect(t.match(/rejected by the voters/g)?.length).toBe(1);
  });
  it("gives no retroactive day to a change whose condition failed", () => {
    const t = row({
      year: 2018, chapter: "218", applies_from: "2015-05-23", uncertain: 0,
      condition_failed: "waited on the voters' approval of Laws 2017, ch. 139 (SB1431), referred to them, which they rejected (2018 General Proposition 305)",
    } as Partial<Event>); // prettier-ignore
    expect(t).toContain("never took effect");
    expect(t).not.toContain("retroactive");
  });
});

describe("a day a later change reaches back over, with no text held for it", () => {
  it("does not speak of a text shown", () => {
    const add = ev({
      year: 1999,
      chapter: "168",
      act_section: "22",
      action: "add",
      effective: "1999-05-05",
      applies_from: "1999-01-01",
    });
    expect(retroactiveOverWords([add], "1999-03-01", false)).toBe(
      "Laws 1999, ch. 168, § 22 (added, in force May 5, 1999) applies back to Jan 1, 1999, so that change later reached back over Mar 1, 1999.",
    );
  });
});

describe("how a history row was read", () => {
  it("takes the class from the basis's opening words only", async () => {
    const { provenanceWords } = await import("../src/routes/Section.tsx");
    expect(
      provenanceWords(
        "read by machines, not checked by a person (glm-ocr and deepseek-ocr-2 agree; GPU re-read of 252963 p. 17, 2026-12-10); review row 1380",
      ),
    ).toBe("Read by machine, not checked by a person.");
    expect(provenanceWords("read by deepseek-ocr-2+glm-ocr")).toBe("Read by machine, not checked by a person.");
    expect(provenanceWords("reviewed against the page by a human reviewer; review row 58")).toBe(
      "Checked against the page by a human reviewer.",
    );
    // a basis that opens otherwise says neither
    expect(provenanceWords("renumbering table; reviewed against the page by a human reviewer")).toBeNull();
    expect(provenanceWords("effective date settled by reading the act's words, read by machines")).toBeNull();
    expect(provenanceWords("as added by this act")).toBeNull();
    expect(provenanceWords(null)).toBeNull();
  });
});

describe("a met condition with the day read", () => {
  it("5-522: states the day, not a 'not before', and writes the special session out", () => {
    const t = row({
      session_slug: "41st-legislature-6th-special-session",
      year: 1993,
      chapter: "1",
      effective: "1994-07-01",
      condition_met: "House Bill 2003 became law as Laws 1993, 6th S.S., ch. 3.",
    });
    expect(t).toContain("effective Jul 1, 1994, on a condition");
    expect(t).not.toContain("not before");
    expect(t).toContain("Condition met: House Bill 2003 became law as Laws 1993, 6th Special Session, ch. 3.");
  });
});

describe("an amendment in force before the section it amends", async () => {
  const { aheadOfAdd } = await import("../src/routes/Section.tsx");
  const add = ev({
    session_slug: "41st-legislature-6th-special-session",
    year: 1993,
    chapter: "1",
    act_section: "27",
    action: "add",
    effective: "1995-01-01",
    effective_kind: "stated",
    uncertain: 0,
  });
  const amend = ev({
    session_slug: "41st-legislature-2nd-regular-session",
    year: 1994,
    chapter: "353",
    act_section: "24",
    effective: "1994-04-26",
    effective_kind: "emergency",
    uncertain: 0,
  });
  it("49-542.03: names the add and its day under the 1994 row", () => {
    expect(aheadOfAdd(amend, [amend, add])).toBe(add);
    const t = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement("ul", null, createElement(EventRow, { e: amend, ahead: add }))),
    ).replace(/<[^>]+>/g, "");
    expect(t).toContain("In force before the section it amends: Laws 1993, 6th Special Session, ch. 1");
    expect(t).toContain("adds it from Jan 1, 1995.");
  });
  it("says nothing of an amendment in force after the add", () => {
    expect(aheadOfAdd({ ...amend, effective: "1995-07-13" }, [amend, add])).toBeUndefined();
  });
});
