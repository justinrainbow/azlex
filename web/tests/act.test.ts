import { describe, expect, it } from "vitest";
import { vetoedItemWords } from "../src/components/ItemVetoes.tsx";
import {
  summaryMatch,
  addedWords,
  basisHref,
  actMatches,
  basisWords,
  conditionOutcome,
  effectiveNoteWords,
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
  it("words an add found in the lead-in's range on its own and after another basis", () => {
    const words = "found inside the range of sections the act's opening sentence names, by the headings of its parts";
    expect(basisWords("in the lead-in's range, by the unit's headings")).toBe(words);
    expect(
      basisWords(
        "reviewed against the page by a human reviewer; review row 12; in the lead-in's range, by the unit's headings",
      ),
    ).toBe(`checked against the printed page by a person; ${words}`);
    expect(
      readWords({
        confidence: "high",
        basis:
          "reviewed against the page by a human reviewer; review row 12; in the lead-in's range, by the unit's headings",
      }),
    ).toBe(`checked against the printed page by a person; ${words}`);
    expect(basisWords("read by glm+deepseek; in the lead-in's range, by the unit's headings")).toBe(
      `read from the page by two machine readers agreeing, not checked by a person; ${words}`,
    );
  });
  it("words a date taken from the act's own effective-date section, after any other basis", () => {
    expect(basisWords("effective date from sec. 4 of this act")).toBe("its effective date from section 4 of the act");
    expect(
      basisWords(
        "reviewed against the page by a human reviewer; review row 726; effective date from sec. 449 B of this act (the remainder of the act)",
      ),
    ).toBe(
      "checked against the printed page by a person; its effective date from section 449 B of the act, which dates the rest of the act",
    );
    expect(
      basisWords(
        "renumbering sentence; effective date from sec. 4 of this act (the act's date; sections 2 and 8 excepted)",
      ),
    ).toBe(
      "read from the sentence of the act that renumbers it; its effective date from section 4 of the act, which dates the act except sections 2 and 8",
    );
    expect(
      basisWords(
        "read by glm+deepseek; in the lead-in's range, by the unit's headings; effective date from sec. 3 of this act",
      ),
    ).toBe(
      "read from the page by two machine readers agreeing, not checked by a person; found inside the range of sections the act's opening sentence names, by the headings of its parts; its effective date from section 3 of the act",
    );
    expect(
      readWords({
        confidence: "high",
        basis:
          "reviewed against the page by a human reviewer; review row 726; effective date from sec. 449 B of this act",
      }),
    ).toBe("checked against the printed page by a person; its effective date from section 449 B of the act");
  });
  it("words a later act's change to the effective-date section", () => {
    expect(basisWords("effective date from sec. 9 of this act (as amended by Laws 1990, ch. 379, sec. 2)")).toBe(
      "its effective date from section 9 of the act, as later changed by Laws 1990, ch. 379, § 2",
    );
    expect(
      basisWords(
        "effective date from sec. 20 C of this act (as amended by Laws 2001, ch. 185, sec. 2, the last of 5 amendments)",
      ),
    ).toBe(
      "its effective date from section 20 C of the act, as last changed by Laws 2001, ch. 185, § 2 (the last of 5 changes)",
    );
    expect(
      basisWords(
        "reviewed against the page by a human reviewer; review row 101; effective date from sec. 449 B of this act (the remainder of the act, as amended by Laws 1990, ch. 379, sec. 2 A)",
      ),
    ).toBe(
      "checked against the printed page by a person; its effective date from section 449 B of the act, which dates the rest of the act, as later changed by Laws 1990, ch. 379, § 2 A",
    );
    expect(basisWords("effective date from sec. 4 of this act (as amended by Laws 2003, 2nd s.s. ch. 7, sec. 6)")).toBe(
      "its effective date from section 4 of the act, as later changed by Laws 2003, 2nd Special Session, ch. 7, § 6",
    );
    expect(
      basisWords(
        "effective date from sec. 4 of this act (the act's date; section 2 excepted, as amended by Laws 2004, ch. 1, sec. 3)",
      ),
    ).toBe(
      "its effective date from section 4 of the act, which dates the act except section 2, as later changed by Laws 2004, ch. 1, § 3",
    );
  });
  it("reads the served forms (3-901, 11-584, 15-105, 14-1201; the acts' own notes)", () => {
    expect(basisWords("effective date from sec. 9 of this act (as amended by Laws 1990, ch. 379, sec. 2)")).toBe(
      "its effective date from section 9 of the act, as later changed by Laws 1990, ch. 379, § 2",
    );
    expect(
      basisWords(
        "effective date from sec. 20 C of this act (as amended by Laws 2001, ch. 185, sec. 2, the last of 7 amendments)",
      ),
    ).toBe(
      "its effective date from section 20 C of the act, as last changed by Laws 2001, ch. 185, § 2 (the last of 7 changes)",
    );
    expect(
      basisWords("effective date from sec. 83 of this act (as amended by Laws 2009, 4th S.S., ch. 2, sec. 1)"),
    ).toBe(
      "its effective date from section 83 of the act, as later changed by Laws 2009, 4th Special Session, ch. 2, § 1",
    );
    expect(
      effectiveNoteWords("effective date from sec. 16 of this act (as amended by Laws 2003, 2nd S.S., ch. 7, sec. 6)"),
    ).toBe(
      "Its effective date from section 16 of the act, as later changed by Laws 2003, 2nd Special Session, ch. 7, § 6",
    );
    expect(
      effectiveNoteWords("effective date from sec. 9 of this act (as amended by Laws 1992, ch. 106, sec. 11)"),
    ).toBe("Its effective date from section 9 of the act, as later changed by Laws 1992, ch. 106, § 11");
  });
  it("words a change made retroactive, and one replacing a date machines read", () => {
    expect(
      basisWords(
        "effective date from sec. 19 of this act (as amended by Laws 2004, ch. 323, sec. 16, made retroactive to 2004-07-02)",
      ),
    ).toBe(
      "its effective date from section 19 of the act, as later changed by Laws 2004, ch. 323, § 16, which that act made retroactive to Jul 2, 2004",
    );
    expect(
      basisWords(
        "effective date from sec. 9 of this act (as amended by Laws 1992, ch. 106, sec. 11, made retroactive to 1992-06-01, the last of 2 amendments)",
      ),
    ).toBe(
      "its effective date from section 9 of the act, as last changed by Laws 1992, ch. 106, § 11, which that act made retroactive to Jun 1, 1992 (the last of 2 changes)",
    );
    expect(
      basisWords(
        "effective date read by deepseek-ocr-2+glm-ocr; effective date from sec. 7 of this act (as amended by Laws 1987, ch. 2, sec. 1, which takes out the date read by machines, 1987-07-01)",
      ),
    ).toBe(
      "its effective date read from the page by two machine readers agreeing, not checked by a person; its effective date from section 7 of the act, as later changed by Laws 1987, ch. 2, § 1, replacing a date read from the page by machines (Jul 1, 1987)",
    );
  });
  it("keeps a settled wait's sentence whole and words a note after it", () => {
    const lead =
      "In force July 13, 1995, the session's general effective date: the bill this act waited on, S.B. 1158, became law as Laws 1995, ch. 101 (approved April 14, 1995); not a date the act prints.";
    expect(effectiveNoteWords(lead)).toBe(lead);
    expect(
      effectiveNoteWords(`${lead} effective date from sec. 9 of this act (as amended by Laws 1990, ch. 379, sec. 2)`),
    ).toBe(`${lead} Its effective date from section 9 of the act, as later changed by Laws 1990, ch. 379, § 2`);
    const two =
      "In force September 15, 1989, the session's general effective date: the bills this act waited on became law: S.B. 1140 as Laws 1989, ch. 311 (approved June 28, 1989) and S.B. 1141 as Laws 1989, ch. 312 (approved June 28, 1989).";
    expect(effectiveNoteWords(`${two} Effective 1989-09-15 except as noted`)).toBe(
      `${two} Effective Sep 15, 1989 except as noted`,
    );
  });
  it("words a row's condition met, before its date note, and keeps a reviewed row reviewed", () => {
    const basis =
      "reviewed against the page by a human reviewer; review row 40; condition met: H.B. 2255 became law as Laws 1997, ch. 222 (approved April 29, 1997), in force July 1, 1998, the date the clause prints; effective date from sec. 109 of this act";
    expect(basisWords(basis)).toBe(
      "checked against the printed page by a person; the condition it waited on was met: H.B. 2255 became law as Laws 1997, ch. 222 (approved April 29, 1997), in force July 1, 1998, the date the clause prints; its effective date from section 109 of the act",
    );
    expect(readWords({ confidence: "high", basis })).toContain("checked against the printed page by a person");
  });
  it("words the act's own effective-date note, leaving a note without the appended form as it was", () => {
    expect(effectiveNoteWords("Effective 1991-01-01 except as noted")).toBe("Effective Jan 1, 1991 except as noted");
    expect(
      effectiveNoteWords(
        "Effective 1991-01-01; effective date from sec. 9 of this act (as amended by Laws 1990, ch. 379, sec. 2)",
      ),
    ).toBe(
      "Effective Jan 1, 1991; its effective date from section 9 of the act, as later changed by Laws 1990, ch. 379, § 2",
    );
    expect(
      effectiveNoteWords("effective date from sec. 9 of this act (as amended by Laws 1990, ch. 379, sec. 2)"),
    ).toBe("Its effective date from section 9 of the act, as later changed by Laws 1990, ch. 379, § 2");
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

  it("words a heading read with a comma or without its period", () => {
    expect(basisWords("heading read without its period")).toBe(
      "its number read from a heading printed without the period after it",
    );
    expect(
      basisWords(
        "reviewed against the page by a human reviewer; review row 9; heading read with a comma for its period",
      ),
    ).toBe(
      "checked against the printed page by a person; its number read from a heading printed with a comma where the period belongs",
    );
  });

  it("words a heading whose title number was misread", () => {
    const note =
      "heading read with its title misread, as 156-236; 15-236 by the lead-in's title and the headings around it";
    const words =
      "its number read as 15-236 from the title the act's opening sentence names and the headings around it, where the scan of its heading reads 156-236";
    expect(basisWords(note)).toBe(words);
    expect(basisWords(`reviewed against the page by a human reviewer; review row 4; ${note}`)).toBe(
      `checked against the printed page by a person; ${words}`,
    );
    expect(basisWords(`renumbering sentence; ${note}`)).toBe(
      `read from the sentence of the act that renumbers it; ${words}`,
    );
  });

  it("words a condition that failed, and tells a met or failed condition from the basis", () => {
    const failed =
      "condition failed: Laws 2017, ch. 139 was rejected by the voters (2018 General Proposition 305), so this change never took effect";
    expect(basisWords(failed)).toBe(
      "the condition it waited on failed: Laws 2017, ch. 139 was rejected by the voters (2018 General Proposition 305), so this change never took effect",
    );
    expect(conditionOutcome(`as so renumbered, is amended; ${failed}`)).toBe("failed");
    expect(
      conditionOutcome(
        "condition met: H.B. 2255 became law as Laws 1997, ch. 222; effective date from sec. 4 of this act",
      ),
    ).toBe("met");
    // several bills joined with "; and ", a date note after them still its own
    expect(
      basisWords(
        "condition met: S.B. 1140 became law as Laws 1989, ch. 311; and S.B. 1141 became law as Laws 1989, ch. 312; effective date from sec. 4 of this act",
      ),
    ).toBe(
      "the condition it waited on was met: S.B. 1140 became law as Laws 1989, ch. 311; and S.B. 1141 became law as Laws 1989, ch. 312; its effective date from section 4 of the act",
    );
    expect(conditionOutcome("renumbering sentence")).toBeNull();
    expect(conditionOutcome(null)).toBeNull();
  });

  it("words a clause the scan misread", () => {
    const note =
      "clause read by machines, not checked by a person: both vision readers print 'Sections 12, 13 and 14' (p. 793) where our OCR reads '12, 18 and 14'";
    const words =
      "its effective-date sentence corrected by machines, not checked by a person: both vision readers print 'Sections 12, 13 and 14' (p. 793) where the text read from the scan reads '12, 18 and 14'";
    const basis = `read by machines, not checked by a person (text layer and glm-ocr agree, matching our OCR's numbers); review row 765; ${note}`;
    expect(isReviewBasis(basis)).toBe(true);
    expect(basisWords(basis)).toBe(`read from the page by machines, not checked by a person; ${words}`);
    expect(basisWords(note)).toBe(words);
  });

  it("keeps a corrected row's earlier basis after who settled it", () => {
    const human = "Civil Code; reviewed against the page by a human reviewer; review row 346";
    expect(basisWords(human)).toBe("checked against the printed page by a person; earlier reading: Civil Code");
    expect(readWords({ confidence: "high", basis: human })).toBe(basisWords(human));
    const machine =
      "read by deepseek-ocr-2+glm-ocr; read by machines, not checked by a person (text layer and glm-ocr agree, matching our OCR); review row 310";
    expect(isReviewBasis(machine)).toBe(true);
    expect(basisWords(machine)).toBe(
      "read from the page by machines, not checked by a person; earlier reading: read from the page by two machine readers agreeing, not checked by a person",
    );
    expect(basisWords(`${human}; effective date from sec. 4 of this act`)).toBe(
      "checked against the printed page by a person; earlier reading: Civil Code; its effective date from section 4 of the act",
    );
  });

  it("words a date from another act, a retroactive act and Council's day for an event", () => {
    expect(
      basisWords(
        "reviewed against the page by a human reviewer; review row 12; effective date from sec. 7 A of Laws 1990, 5th S.S., ch. 1, which dates these sections of this act",
      ),
    ).toBe(
      "checked against the printed page by a person; its effective date from Laws 1990, 5th Special Session, ch. 1, § 7 A, which dates these sections of the act",
    );
    expect(
      isReviewBasis(
        "reviewed against the page by a human reviewer; review row 12; effective date from sec. 3 of Laws 1990, ch. 4, which dates these sections of this act",
      ),
    ).toBe(true);
    expect(basisWords("applies from May 1, 1992, by sec. 3 of Laws 1992, ch. 339, which makes it retroactive")).toBe(
      "it applies from May 1, 1992, made retroactive by Laws 1992, ch. 339, § 3",
    );
    const council =
      "effective date from Legislative Council's table: the act's clause names an event with no calendar day, and Council gives November 5, 2016";
    expect(basisWords(council)).toBe(
      "its effective date from Legislative Council's table: the act's clause names an event with no calendar day, and Council gives November 5, 2016",
    );
    expect(
      basisWords(
        "condition met: S.B. 1223 section 24 became law in Laws 2013, ch. 197 (approved May 7, 2013), in force September 13, 2013, the session's general effective date",
      ),
    ).toBe(
      "the condition it waited on was met: S.B. 1223 section 24 became law in Laws 2013, ch. 197 (approved May 7, 2013), in force September 13, 2013, the session's general effective date",
    );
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
    // an article with no chapter is often the chapter's number misread (Laws 1960, ch. 119, sec. 1)
    const misread = { action: "add_article", section: null, scope_title: "15", scope_article: "6.1" };
    expect(scopeWords(misread)).toBe("title 15");
    expect(addedWords(misread)).toBeNull();
    expect(scopeWords({ action: "add_article", section: null, scope_article: "5" })).toBeNull();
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
