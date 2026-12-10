// A conditional change's date and what gives it, a condition that failed or was met, an amendment that takes effect
// with a later add, and a section no compilation holds under its number (get_section_history, builds after
// v2026.12.08). Examples are real rows of v2026.12.08 as the proposed tool reads them.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { EventRow, effectiveSourceWords, takesEffectWithWords, type Event } from "../src/routes/Section.tsx";
import { caveatLabel, kind } from "../src/components/Envelope.tsx";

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
      "Date from the act's own effective-date clause, whose condition was met. Condition met: House Bill 2255 became law as Laws 1997, ch. 222.",
    );
  });
  it("says a source that is the met condition once (15-711.01)", () => {
    const met = "House Bill 2035 became law as Laws 2021, ch. 415";
    const t = row({ effective: "2021-09-29", effective_source: met, condition_met: met });
    expect(t).toContain("Condition met: House Bill 2035 became law as Laws 2021, ch. 415.");
    expect(t).not.toContain("Date from House Bill");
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
