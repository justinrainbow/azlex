import { describe, expect, it } from "vitest";
import { vetoedItemWords } from "../src/components/ItemVetoes.tsx";
import {
  summaryMatch,
  addedWords,
  basisHref,
  actMatches,
  basisWords,
  itemVetoes,
  laterSections,
  onePerNumber,
  isReviewBasis,
  oldCodeCite,
  readWords,
  scopeJoin,
  scopeWords,
  sessionLawHref,
  sessionLawWords,
} from "../src/routes/Act.tsx";

describe("a change's basis on the act page", () => {
  it("says a repeal taken from a repealed range is not named in the act", () => {
    const basis =
      "inferred from the range the act repeals (41-729 through 41-731); the section is known from Laws 1964, ch. 55";
    expect(basisWords(basis)).toBe(
      "not named in the act: it lies inside the range the act repeals (§§ 41-729 through 41-731), and is known from Laws 1964, ch. 55",
    );
    expect(readWords({ confidence: "high", basis })).toBe("worked out from the range, not printed");
  });
  it("tells the reader who settled a reviewed change, not the review row", () => {
    expect(basisWords("reviewed against the page by the user; review row 12")).toBe(
      "checked against the printed page by a person",
    );
    expect(basisWords("reviewed against the page by the user (covered by #17's page sentence); review row 18")).toBe(
      "checked against the printed page by a person",
    );
    expect(basisWords("reviewed against the page by a human reviewer; review row 12")).toBe(
      "checked against the printed page by a person",
    );
    expect(
      basisWords("reviewed against the page by a human reviewer (the reviewer's reading of #17's page); review row 18"),
    ).toBe("checked against the printed page by a person");
    expect(basisWords("settled by Legislative Council's Table of Sections Affected; review row 7")).toBe(
      "settled by Legislative Council's Table of Sections Affected",
    );
    expect(
      basisWords("read by machines, not checked by a person (two vision readers matching the OCR); review row 40"),
    ).toBe("read from the page by machines, not checked by a person");
    // a phrase of the act's own passes through as printed
    expect(basisWords("Arizona Code of 1939")).toBe("Arizona Code of 1939");
  });
  it("says in words how a machine-read row and a chaptered-text row were read, and links the archived page", () => {
    expect(basisWords("read by deepseek-ocr-2+glm-ocr")).toBe(
      "read from the page by two machine readers agreeing, not checked by a person",
    );
    const chaptered =
      "read from azleg.gov's chaptered version (http://www.azleg.state.az.us:80/legtext/45leg/1r/laws/0377.htm, Wayback capture 2001-07-21); also in the act's title, which adds its chapter or article";
    expect(basisWords(chaptered)).toBe(
      "read from azleg.gov's chaptered text, archived Jul 21, 2001; also in the act's title, which adds its chapter or article",
    );
    expect(basisHref(chaptered)).toBe(
      "https://web.archive.org/web/20010721/http://www.azleg.state.az.us:80/legtext/45leg/1r/laws/0377.htm",
    );
    expect(basisHref("renumbering table")).toBeNull();
  });
});

describe("a change's target on the act page", () => {
  it("cites a session law with its special session, and links it only where a year and chapter find it", () => {
    const special = {
      action: "amend",
      target_kind: "session_law",
      target_year: 1915,
      target_session: "special-2",
      target_chapter: "5",
      target_section: "118",
    };
    expect(sessionLawWords(special)).toBe("Laws 1915, 2nd special session, ch. 5, sec. 118");
    expect(sessionLawHref(special)).toBeNull();
    const regular = {
      action: "repeal",
      target_kind: "session_law",
      target_year: 1999,
      target_session: "regular",
      target_chapter: "211",
      target_section: "67",
    };
    expect(sessionLawWords(regular)).toBe("Laws 1999, ch. 211, sec. 67");
    expect(sessionLawHref(regular)).toBe("/acts/1999/211");
    expect(sessionLawHref({ ...special, target_session_slug: "2nd-legislature-2nd-special-session" })).toBe(
      "/acts/2nd-legislature-2nd-special-session/5",
    );
  });
  it("says how a scope attaches: moved for placement in an article, added to it, otherwise in it", () => {
    const moved = {
      action: "renumber",
      section: "43-1086",
      scope_title: "43",
      scope_chapter: "10",
      scope_article: "5",
    };
    expect(scopeWords(moved)).toBe("title 43, ch. 10, art. 5");
    expect(scopeJoin(moved)).toBe("for placement in");
    expect(scopeJoin({ ...moved, new_number: "43-1161" })).toBe("in");
    expect(scopeJoin({ action: "add", section: "28-251", scope_title: "28", scope_chapter: "2" })).toBe("to");
    expect(scopeJoin({ action: "add_article", scope_title: "42", scope_chapter: "4" })).toBe("to");
    expect(scopeWords({ action: "amend", section: "1-101" })).toBeNull();
  });
  it("says what an added chapter or article is and where it goes, once the index carries its number", () => {
    expect(addedWords({ action: "add_chapter", scope_title: "28", scope_chapter: "5" })).toEqual({
      added: "chapter 5",
      where: "title 28",
    });
    expect(addedWords({ action: "add_article", scope_title: "28", scope_chapter: "8", scope_article: "9" })).toEqual({
      added: "article 9",
      where: "title 28, ch. 8",
    });
    // older rows carry only the scope the article is added to; the scope alone says where
    expect(addedWords({ action: "add_article", scope_title: "28", scope_chapter: "8" })).toBeNull();
    expect(addedWords({ action: "add", section: "28-251", scope_title: "28", scope_chapter: "2" })).toBeNull();
  });
  it("cites an earlier code's section as a reader would", () => {
    expect(oldCodeCite("AC1939 67-1729a")).toBe("§ 67-1729a");
    expect(oldCodeCite("RS1913 Civil 3768")).toBe("Civil Code § 3768");
    expect(oldCodeCite("RS1901 Penal 711")).toBe("Penal Code § 711");
    expect(oldCodeCite("13-1641")).toBeNull();
  });
  it("puts who settled a reviewed row under how it was read, in place of the bare confidence", () => {
    expect(readWords({ confidence: "high", basis: "as amended by Laws 1985, chapter 78, section 1" })).toBe("clear");
    expect(readWords({ confidence: "high", basis: "reviewed against the page by the user; review row 12" })).toBe(
      "checked against the printed page by a person",
    );
    expect(readWords({ confidence: "low", basis: "read by machines, not checked by a person (x); review row 3" })).toBe(
      "check the text; read from the page by machines, not checked by a person",
    );
    expect(isReviewBasis("renumbering table")).toBe(false);
  });
});

describe("a long act's later sections", () => {
  const units = ["3", "4", "93", "94", "118"].map((number) => ({ number }));
  it("run from the last section listed, whose changes can be cut midway, to the act's end", () => {
    expect(laterSections(units, "93")).toEqual(["93", "94", "118"]);
  });
  it("are every section where the last listed is not among them", () => {
    expect(laterSections(units, "7")).toEqual(["3", "4", "93", "94", "118"]);
    expect(laterSections(units, undefined)).toHaveLength(5);
    expect(laterSections([...units, { number: "118" }], "94")).toEqual(["94", "118"]);
  });
});

describe("an act's text list", () => {
  it("lists a section held in two pieces under one number once, with how many", () => {
    const units = [
      { number: "112", heading: null },
      { number: "113", heading: null },
      { number: "113", heading: "Repeal" },
      { number: "114", heading: null },
    ];
    expect(onePerNumber(units)).toEqual([
      { number: "112", heading: null, parts: 1 },
      { number: "113", heading: "Repeal", parts: 2 },
      { number: "114", heading: null, parts: 1 },
    ]);
  });
});

describe("the filter over a session's acts", () => {
  const a = { chapter: "1", bill: "HB2785", subject: "CONDUCT OF ELECTIONS", title_text: null };
  it("finds a bill as the page shows it and as the index writes it", () => {
    expect(actMatches(a, "hb 2785")).toBe(true);
    expect(actMatches(a, "hb2785")).toBe(true);
    expect(actMatches(a, "elections")).toBe(true);
    expect(actMatches(a, "sb 2785")).toBe(false);
    expect(actMatches(a, "")).toBe(true);
  });
});

describe("the parser's names for how it read a change", () => {
  it("are put in the reader's words; a phrase of the act's own is kept", () => {
    expect(basisWords("as so renumbered, is amended")).toBe(
      "amended under its new number, in the section of the act that renumbers it",
    );
    expect(basisWords("renumbering table")).toBe("read from the act's list of old numbers, each with its new one");
    expect(basisWords("renumbering sentence")).toBe("read from the sentence of the act that renumbers it");
    expect(basisWords("as added by this act")).toBe("as added by this act");
  });
});

describe("an act's item-veto letters", () => {
  it("are the letters marked line item, and none where the bill has no letter", () => {
    const whole = { bill: "SB1350", line_item: false };
    const items = { bill: "SB1365", line_item: true };
    expect(itemVetoes([whole, items])).toEqual([items]);
    expect(itemVetoes(null)).toEqual([]);
  });
});

describe("vetoedItemWords (components/ItemVetoes)", () => {
  it("says what the struck section would have done", () => {
    expect(vetoedItemWords({ act_section: "6", action: "amend" })).toBe("Sec. 6, which would have amended");
    expect(vetoedItemWords({ act_section: "9", action: "add_article" })).toBe(
      "Sec. 9, which would have added an article",
    );
    expect(vetoedItemWords({ act_section: "10", action: null })).toBe("Sec. 10");
    expect(vetoedItemWords({ act_section: "11", action: "mention" })).toBe("Sec. 11");
  });
});

describe("summaryMatch", () => {
  it("notes a summary tied by its bill number alone", () => {
    const words = "Matched by the bill number the book prints; it prints no chapter for it.";
    expect(summaryMatch("bill")).toBe(words);
    // the act's bill confirmed is not the book's reading of the entry's
    expect(summaryMatch("bill, confirmed")).toBe(words);
    expect(summaryMatch("chapter")).toBeNull();
    expect(summaryMatch(undefined)).toBeNull();
  });
});
