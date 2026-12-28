// Caveats are written for agents; the page rewords them (src/caveats.ts). Every caveat template in
// azlex_mcp/store.py is filled with sample values and must come out without a tool's vocabulary, so a new
// agent-worded caveat fails here rather than reaching a reader.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { readerText, rosterGaps } from "../src/caveats.ts";
import { LABEL, caveatLabel, chamberRunsWords, kind, runsWords, unconfirmed } from "../src/components/Envelope.tsx";
import { repoRoot } from "./setup.ts";

const AGENT_WORDS =
  /\b\w+=|\bpass\b|(?<!roll )\bcall\b|\bget_\w+|\braise\b|`|\bslugs?\b|\boffset\b|\bmax_chars\b|\b[a-z]+_[a-z_]+\b|\d+(?:st|nd|rd|th)-legislature-|\bsnapshots?\b|\(s\)|<!--/i;

const joined = (s: string) =>
  [...s.matchAll(/f?(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')/g)]
    .map((p) => p[1] ?? p[2])
    .join("")
    .replaceAll('\\"', '"')
    .replaceAll("\\'", "'")
    .replace(/\{[^{}]*\}/g, "12")
    // a chosen wording inside a field, {'One of these prints' if n == 1 else f'12 of these print'}: the plural
    .replace(/\{'[^']*' if [^{}]*? else f?'([^']*)'\}/g, "$1");

function templates(): { code: string; text: string }[] {
  const src = readFileSync(join(repoRoot, "azlex_mcp", "store.py"), "utf8");
  const call = /caveat\(\s*"(\w+)",\s*((?:f?(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\s*)+)[,)]/g;
  // the gap notes (FLOOR_VOTE_GAPS = (...)) go out as parser_recall caveats too
  const gaps = /^[A-Z_]+_GAPS = \(\n((?:\s+f?(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\n)+)\)/gm;
  // a caveat whose text is chosen: caveat("parser_recall", "the one line ..." if inside else FLOOR_VOTE_GAPS)
  const chosen = /caveat\(\s*"(\w+)",\s*((?:f?(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\s*)+)\s*if\b/g;
  // a caveat's text built first: text = (f"..." f"...") before caveat("snapshot_gap", text, ...)
  const built = /^\s+text = \(\n((?:\s+f?(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\n)+)\s+\)/gm;
  // each built text goes out under the code of the next caveat(..., text) after it
  const textCalls = [...src.matchAll(/caveat\(\s*"(\w+)",\s*text\b/g)];
  const builtCode = (at: number) => textCalls.find((c) => (c.index ?? 0) > at)?.[1] ?? "not_found";
  return [
    ...[...src.matchAll(call)].map((m) => ({ code: m[1], text: joined(m[2]) })),
    ...[...src.matchAll(chosen)].map((m) => ({ code: m[1], text: joined(m[2]) })),
    ...[...src.matchAll(built)].map((m) => ({ code: builtCode(m.index ?? 0), text: joined(m[1]) })),
    ...[...src.matchAll(gaps)].map((m) => ({ code: "parser_recall", text: joined(m[1]) })),
  ];
}

const gap = (rest: string) =>
  readerText("snapshot_gap", `The newest snapshot of 13-4517 at or before 2026 is from 2025${rest}`);

describe("readerText", () => {
  const all = templates();

  it("finds the store's caveat templates", () => {
    expect(all.length).toBeGreaterThan(30);
  });

  it.each(all.map((t) => [t.code, t.text]))("rewords %s: %s", (code, text) => {
    expect(readerText(code, text)).not.toMatch(AGENT_WORDS);
  });

  // a note on what a source covers is edited, never replaced, so the years the server gives reach the page
  it.each(
    all.filter((t) => t.code === "parser_recall" && t.text.length > 200).map((t) => [t.text.slice(0, 40), t.text]),
  )("keeps the years of %s…", (_, text) => {
    const out = readerText("parser_recall", text);
    for (const y of text.match(/\b(?:19|20)\d\d\b/g) ?? []) expect(out).toContain(y);
  });

  it("says a section's gap in a compilation's terms, in each of its three cases", () => {
    expect(gap("; 3 indexed act(s) touched it after that. The text as of 2026 is not known.")).toBe(
      "The newest compilation that holds 13-4517 is from 2025. 3 acts in the index changed it after that. The text as of 2026 is not known.",
    );
    expect(gap("; 1 indexed act(s) touched it after that. The text as of 2026 is not known.")).toContain(
      "One act in the index changed it",
    );
    expect(
      gap(
        "; no indexed act touched it after that, but 1 session(s) in between have no acts indexed, so a change there would not show. The text as of 2026 is not known.",
      ),
    ).toBe(
      "The newest compilation that holds 13-4517 is from 2025. No act in the index changed it after that, but one session in between has no acts indexed, so a change there would not show. The text as of 2026 is not known.",
    );
    expect(
      gap(
        ". No indexed act touched it after that, and every session in between has its acts indexed, so the text is probably unchanged; no compilation after 2025 confirms it.",
      ),
    ).toBe(
      "The newest compilation that holds 13-4517 is from 2025. No act in the index changed it after that, and every session in between has its acts indexed, so the text is probably unchanged; no compilation after 2025 confirms it.",
    );
  });

  it("says a gap where the sessions in between were not all read, and the journals' one line, in a reader's words", () => {
    expect(
      gap(
        "; no indexed act touched it after that, but the act parser read under 95% of 2 session(s) in between, so a change there may not show. The text as of 2026 is not known.",
      ),
    ).toBe(
      "The newest compilation that holds 13-4517 is from 2025. No act in the index changed it after that, but less than 95% of each of 2 sessions in between could be read for what they changed, so a change there may not show. The text as of 2026 is not known.",
    );
    expect(
      gap(
        ". No indexed act touched it after that, and the act parser read nearly all of every session in between, so the text is probably unchanged; no compilation after 2025 confirms it.",
      ),
    ).toContain(
      "nearly all of every session in between was read for what it changed, so the text is probably unchanged",
    );
    for (const t of [
      "Roll calls as the chambers' journals print them, names as printed; `coverage.floor_vote_gaps` gives the years each journal holds and what `outcome_basis`, `checks` and `member` mean.",
      "Sponsors from the journals' histories of bills, names as printed; `coverage.sponsor_gaps` gives the years each source holds.",
    ])
      expect(readerText("parser_recall", t)).not.toMatch(AGENT_WORDS);
  });

  it("calls a gap with no act and no unindexed session unconfirmed, not a gap", () => {
    expect(unconfirmed({ code: "snapshot_gap", text: "", acts: [] })).toBe(true);
    expect(unconfirmed({ code: "snapshot_gap", text: "", acts: [], sessions: ["x"] })).toBe(false);
    expect(unconfirmed({ code: "snapshot_gap", text: "", acts: [{ year: 2026 }] })).toBe(false);
    expect(unconfirmed({ code: "partial_title", text: "", acts: [] })).toBe(false);
    expect(unconfirmed({ code: "snapshot_gap", text: "", acts: [], parser_recall: ["x"] })).toBe(false);
    expect(caveatLabel({ code: "parser_recall", text: "Sponsors from the journals' histories of bills, names" })).toBe(
      "From the journals",
    );
    expect(caveatLabel({ code: "parser_recall", text: "Roll calls as the chambers' journals print them, names" })).toBe(
      "As printed",
    );
    expect(caveatLabel({ code: "parser_recall", text: "Floor roll calls come from the chambers' journals" })).toBe(
      LABEL.parser_recall,
    );
  });

  it("names sessions and keeps the numbers", () => {
    expect(
      readerText("truncated", "Listing 1-200 of 265; pass offset=200 for the next, or chapter= or bill= for one act."),
    ).toBe("This page lists acts 1–200 of 265; Next shows the rest.");
    expect(
      readerText(
        "ambiguous",
        "4 other session(s) of 1998 also match: 43rd-legislature-3rd-special-session, 43rd-legislature-4th-special-session. " +
          "This is 43rd-legislature-2nd-regular-session; pass that session's slug for another one.",
      ),
    ).toBe(
      "This is the 43rd Legislature, 2nd Regular Session. 1998 also has 4 other sessions with this number: " +
        "the 43rd Legislature, 3rd Special Session, the 43rd Legislature, 4th Special Session.",
    );
    expect(readerText("not_found", "No roster or officials for 1st-legislature-regular-session.")).toBe(
      "No roster or officials for 1st Legislature, Regular Session.",
    );
  });

  it("leaves plain caveats alone", () => {
    const t = "The current compilation is still being crawled.";
    expect(readerText("live_crawl_in_progress", t)).toBe(t);
  });
});

const said = (t: string) =>
  readerText("unofficial_results", `From the results site as of ${t}, Arizona time: not the canvass.`);

describe("a section no compilation holds", () => {
  it("does not say compilation twice", () => {
    expect(
      readerText(
        "no_snapshot",
        "No compilation snapshot holds 41-729.01. Acts that cite it are listed by get_section_history.",
      ),
    ).toBe("No compilation holds 41-729.01. The acts that cite it are in its history, below.");
  });
});

describe("a count's moment", () => {
  it("is put in the reader's words, morning and afternoon", () => {
    expect(said("2026-11-12 09:06")).toBe(
      "From the results site as of Nov 12, 2026 at 9:06 am, Arizona time: not the canvass.",
    );
    expect(said("2026-11-12 18:30")).toContain("as of Nov 12, 2026 at 6:30 pm, Arizona time");
    expect(said("2026-11-12 00:05")).toContain("at 12:05 am");
  });
});

describe("caveat labels", () => {
  it("has a reader's label for every code the server can send", () => {
    const src = readFileSync(join(repoRoot, "azlex_mcp", "store.py"), "utf8");
    const list = /^CAVEAT_CODES = \(\n([\s\S]*?)\n\)/m.exec(src)?.[1] ?? "";
    const codes = [...list.matchAll(/"(\w+)"/g)].map((m) => m[1]);
    expect(codes.length).toBeGreaterThan(20);
    expect(codes.filter((c) => !LABEL[c])).toEqual([]);
  });

  it("warns where a later act undid a renumbering the history still shows", () => {
    const c = {
      code: "renumbering_repealed",
      text: "Laws 1973, ch. 157 repealed the section of Laws 1972, ch. 141 that had renumbered this section as 41-831 (sec. 59), and then repealed this version of 41-751 by name (sec. 60).",
    };
    expect(caveatLabel(c)).toBe("Renumbering undone");
    expect(kind(c)).toBe("warn");
  });

  it("notes a section amended under a number no act read adds", () => {
    const c = {
      code: "add_not_read",
      text: "41-734 was amended after Laws 1972, ch. 141 moved it to 41-834. No act read adds a section under this number in between, so the section these amendments change is not shown as added.",
    };
    expect(caveatLabel(c)).toBe("Adding act not read");
    expect(kind(c)).toBe("note");
  });

  it("notes an amendment retroactive only in part, and an act's day moved after it passed", () => {
    const part = {
      code: "retroactive_in_part",
      text: 'The retroactive day reaches only the part of 42-1310.01 the clause names (subsection A, paragraph 42), not the whole amendment: "Section 42-1310.01, subsection A, paragraph 42, as amended by this act, applies retroactively to July 17, 1994"',
    };
    expect(caveatLabel(part)).toBe("Retroactive in part");
    expect(kind(part)).toBe("note");
    expect(readerText(part.code, part.text)).toBe(part.text);
    const late = {
      code: "amended_late",
      text: "Laws 1996, ch. 76, sec. 306 moved this act's day from January 1, 1997 to October 1, 1997. Laws 1996, ch. 76 itself took effect October 1, 1997, so read literally the move came after the first day had passed. The index serves the moved day.",
    };
    const misread =
      "The retroactive days reach only the parts of 42-1310.13 the clauses name, each from its own day: subsection A, paragraph 4 from July 2, 1984; subsection A, paragraph 3 from January 1, 1986. The day shown is that of subsection A, paragraph 3. The clauses: \"... section 42-1310.13, subsection A, paragraph 3 ...\"; clause read by machines, not checked by a person: both vision readers print 'paragraph 3' (p. 949) where our OCR reads 'paragraph 8'; clause read by machines, not checked by a person: both vision readers print '42-1310.13' (p. 949) where our OCR reads '42-1810.18'";
    expect(readerText("retroactive_in_part", misread)).toBe(
      misread.replaceAll(" our OCR ", " the text read from the scan "),
    );
    expect(caveatLabel(late)).toBe("Date moved late");
    expect(
      readerText(
        "added_again",
        "Laws 2000, 4th S.S., ch. 1 added 11-826 again; Laws 1981, 2nd S.S., chapter 2, section 6 named it.",
      ),
    ).toBe(
      "Laws 2000, 4th Special Session, ch. 1 added 11-826 again; Laws 1981, 2nd Special Session, chapter 2, section 6 named it.",
    );
    expect(readerText("added_again", "(Laws 1912, S.S., chapter 5) and Laws 1920, S.S., ch. 3")).toBe(
      "(Laws 1912, Special Session, chapter 5) and Laws 1920, Special Session, ch. 3",
    );
    expect(kind(late)).toBe("note");
    expect(readerText(late.code, late.text)).toBe(late.text);
  });
});

describe("rosterGaps", () => {
  const computed =
    "Rosters are held for 1912-2026 (one a legislature to 1947), none for 1950. 1975: the Session Laws print no " +
    "roster; the members are the journals' roster (each row's note says so). 1974's roster lists only districts " +
    "1-23. Districts are not given before 1967 (members were elected by county); in 1967-1970 Maricopa and Pima " +
    "members carry their lettered subdistrict in the member's note. A few sessions list fewer members than sat " +
    "(2000, 2001, 2007 among them); a member missing from a roster may simply not have been read.";
  const last =
    "A few sessions list fewer members than sat (2000, 2001, 2007 among them); a member missing from a roster may simply not have been read.";
  it("keeps a computed text's sentences for the session's own year", () => {
    expect(rosterGaps(computed, 2024)).toBe(last);
    expect(rosterGaps(computed, 1975)).toBe(
      `1975: the Session Laws print no roster; the members are the journals' roster (each row's note says so). ${last}`,
    );
    expect(rosterGaps(computed, 1974)).toBe(`1974's roster lists only districts 1-23. ${last}`);
    expect(rosterGaps(computed, 1950)).toMatch(
      /^Rosters are held for 1912-2026 \(one a legislature to 1947\), none for 1950\. /,
    );
    expect(rosterGaps(computed, 1969)).toMatch(/^Districts are not given before 1967/);
  });
  const gaps =
    "No roster is printed for 1975, and 1974's lists only districts 1-23. Districts are not given before 1967 " +
    "(members were elected by county); in 1967-1970 Maricopa and Pima members carry their lettered subdistrict in " +
    "`note`. A few sessions list fewer members than sat (2000, 2001, 2007 among them); a member missing from a " +
    "roster may simply not have been read.";
  it("keeps only the closing warning on a recent session", () => {
    expect(rosterGaps(gaps, 2024)).toBe(
      "A few sessions list fewer members than sat (2000, 2001, 2007 among them); a member missing from a roster may simply not have been read.",
    );
  });
  it("keeps the district sentence before 1971 and the 1974-75 sentence for those years", () => {
    expect(rosterGaps(gaps, 1969)).toMatch(/^Districts are not given before 1967/);
    expect(rosterGaps(gaps, 1969)).not.toMatch(/1975/);
    expect(rosterGaps(gaps, 1975)).toMatch(/^No roster is printed for 1975/);
    expect(rosterGaps(gaps, 1975)).not.toMatch(/Districts are not given/);
  });
  it("keeps a prefix about this session, and the whole text without a year or for another caveat", () => {
    const short = "Fewer members were read than the chambers seat in: 2007. " + gaps;
    expect(rosterGaps(short, 2007)).toMatch(
      /^Fewer members were read than the chambers seat in: 2007\. A few sessions/,
    );
    expect(rosterGaps(gaps, null)).toBe(gaps);
    expect(rosterGaps("Some other caveat.", 2024)).toBe("Some other caveat.");
  });
});

describe("partial_title", () => {
  it("gives the caveat's counts the page's thousands separators", () => {
    expect(readerText("partial_title", "The 2024 compilation holds 1323 of 1383 sections of title 36.")).toBe(
      "The 2024 compilation holds 1,323 of the 1,383 sections of title 36.",
    );
    expect(readerText("partial_title", "The 1999 compilation holds 98 of 101 sections of title 1.")).toBe(
      "The 1999 compilation holds 98 of the 101 sections of title 1.",
    );
  });
});

describe("readerText on the sentences the store appends outside its templates", () => {
  it("sends the reader to the section's history instead of naming the tool", () => {
    expect(
      readerText(
        "no_snapshot",
        "No snapshot of 36-2801 at or before 2010; the earliest is 2012. Acts that cite it are listed by get_section_history.",
      ),
    ).not.toMatch(/get_section_history/);
    expect(readerText("no_snapshot", "x. Acts that cite it are listed by get_section_history.")).toMatch(
      /history, below/,
    );
  });
});

describe("item_veto", () => {
  it("names no tool or field", () => {
    const out = readerText(
      "item_veto",
      "The Governor item-vetoed 5 of this act's sections (`item_vetoed`): what they printed never became law and is not among `changes`. Only sections checked so far are listed; call get_vetoes for the letter.",
    );
    expect(out).toBe(
      "The Governor vetoed 5 of this act's sections: what they printed never became law and is not among the changes listed. Only sections checked so far are listed; the Governor's letter is on the act's veto page.",
    );
  });
});

describe("the tools' bounded answers (976cd285)", () => {
  it("names the versions a compilation holds", () => {
    expect(readerText("not_found", "No version 99 of 13-3603 in the 2023 compilation; it holds [1].")).toBe(
      "The 2023 compilation has no version 99 of § 13-3603; it holds one version.",
    );
    expect(readerText("not_found", "No version 4 of 1-215 in the 2021 compilation; it holds [1, 2].")).toBe(
      "The 2021 compilation has no version 4 of § 1-215; it holds versions 1, 2.",
    );
  });
  it("says one budget book or a run of them", () => {
    const tail =
      " books print each agency's performance measures and the Executive's narrative beside its money tables: x";
    expect(readerText("parser_recall", `The FY2008-FY2013${tail}`)).toMatch(
      /^The fiscal 2008 to 2013 budget books print/,
    );
    expect(readerText("parser_recall", `The FY2010-FY2010${tail}`)).toMatch(/^The fiscal 2010 budget book prints/);
  });
});

describe("the inferred winners' note", () => {
  it("names the Corporation Commission's basis and the fills left unmarked", () => {
    const text = readerText(
      "winner_inferred",
      "14 winners are not marked in the canvass as read, and are filled from other evidence (each one's winner basis says which): 'roster', …",
    );
    expect(text).toMatch(/^14 winners are not marked in the canvass as read and are filled from other evidence/);
    expect(text).toMatch(/Corporation Commission race the top candidates, one for each seat/);
    expect(text).not.toMatch(/stay unmarked/);
  });
});

describe("a comparison across a renumbering", () => {
  const diff = {
    code: "number_reused",
    text: "Laws 2003, ch. 133 renumbered 20-1691.02 to 20-1691.03; Laws 2003, ch. 133 renumbered 20-1691.01 to 20-1691.02. The two years may show different sections under the number 20-1691.02, so this diff may compare two sections rather than one section's change. See the section's history.",
  };
  it("is a warning on the comparison, as the server words it, and a note on a section's history", () => {
    expect(kind(diff)).toBe("warn");
    expect(readerText(diff.code, diff.text)).toBe(diff.text);
    expect(kind({ code: "number_reused", text: "13-703.01 was repealed or renumbered and later added again: x" })).toBe(
      "note",
    );
  });
});

describe("the sponsors tool's sources, introduced texts split at the colon", () => {
  it("says the colon divides prime sponsors from co-sponsors", () => {
    const text =
      "For 1997-2006, azleg.gov's pages of the time (as Wayback captured them, each with a link to its page): a bill's status overview (1997-2003) gives each sponsor's role (prime, cosponsor), else its introduced text's \"Introduced by\" names (those before its colon prime, those after it co-sponsors); 2005-2006 hold only the bills whose texts were captured.";
    expect(readerText("description", text)).toBe(
      "For 1997-2006, azleg.gov's pages of the time (as the Wayback Machine saved them; each links the copy it was read from): a bill's status overview (1997-2003) gives each sponsor's role (prime or co-sponsor), else its introduced text's “Introduced by” line does (the names before its colon are prime sponsors, those after it co-sponsors); 2005-2006 hold only the bills whose texts were captured.",
    );
    const live = text.replace(
      "(as Wayback captured them, each with a link to its page)",
      "(as Wayback captured them, or fetched from azleg.gov where it never did; each row links to the copy read)",
    );
    expect(readerText("description", live)).toContain(
      "(as the Wayback Machine saved them, or fetched from azleg.gov where it never did; each links the copy it was read from)",
    );
  });
});

describe("coverage years in words", () => {
  it("writes runs of years and each chamber's runs", () => {
    expect(runsWords([[1997, 2003]])).toBe("1997–2003");
    expect(
      runsWords([
        [2003, 2005],
        [2007, 2007],
      ]),
    ).toBe("2003–2005, 2007");
    expect(runsWords([])).toBe("none");
    expect(runsWords(["a"])).toBeNull();
    expect(chamberRunsWords({ house: [[2019, 2020]], senate: [[2021, 2021]] })).toBe("House 2019–2020; Senate 2021");
    expect(chamberRunsWords({ house: { 2019: 4 } })).toBeNull();
  });
});

describe("multiple_versions, version-only repeals", () => {
  it("drops the field name", () => {
    const t =
      'Laws 1995, ch. 20, sec. 3 repealed the version of 1-101 as amended by Laws 1992, ch. 5; the section continued (its text is held after). A repeal that names one version ("as amended by Laws ...") ended that version only; each such event has version_only.';
    expect(readerText("multiple_versions", t)).toBe(
      'Laws 1995, ch. 20, sec. 3 repealed the version of 1-101 as amended by Laws 1992, ch. 5; the section continued (its text is held after). A repeal that names one version ("as amended by Laws ...") ended that version only; the history marks each such repeal.',
    );
  });
});

describe("alsoPrintedWords, a misread reprint figure", () => {
  it("says the figure was misread there", async () => {
    const { alsoPrintedWords } = await import("../src/components/Measures.tsx");
    expect(
      alsoPrintedWords([{ session_slug: "x", year: 1979, yes: 500, no: null, misread: ["no"] }], {
        yes: 500,
        no: 368229,
      }),
    ).toBe(
      "Also printed in the 1979 volume (500 yes, the no count misread; the figure above is Legislative Council's).",
    );
  });
});

describe("a reprint under a misread number (1980's Proposition 300 printed as 800)", () => {
  it("names the number it is printed as, and says nothing of Council's figure", async () => {
    const { alsoPrintedWords } = await import("../src/components/Measures.tsx");
    expect(
      alsoPrintedWords([{ session_slug: "x", year: 1981, yes: 5, no: 6, number: 800, misread: ["number"] }], {
        yes: 5,
        no: 6,
      }),
    ).toBe("Also printed in the 1981 volume, printed as Proposition 800 (the same figures).");
  });
  it("sends the misread number to the measure it is, and says why there", async () => {
    const { misreadNumber, misreadWords } = await import("../src/components/Measures.tsx");
    const m = {
      number: 300,
      note: "No Proposition 800 was on the ballot: …",
      also_printed: [{ session_slug: "x", year: 1981, yes: 5, no: 6, number: 800, misread: ["number" as const] }],
    };
    expect(misreadNumber([m], "800")).toBe(300);
    expect(misreadNumber([m], "300")).toBeNull();
    expect(misreadNumber([{ number: 300, note: null }], "800")).toBeNull();
    expect(misreadWords(m, "800")).toBe(
      'No Proposition 800 was on the ballot: the 1981 volume\'s "800" is a misreading of this one.',
    );
    expect(misreadWords(m, "301")).toBeNull();
  });
});

describe("atElection, a referral whose election is held only as its year", () => {
  it("reads 'in 1974', not 'at the 1974'", async () => {
    const { atElection } = await import("../src/components/Measures.tsx");
    expect(atElection("1974")).toBe(" in 1974");
    expect(atElection("2010 General")).toBe(" at the 2010 General election");
    expect(atElection(null)).toBe("");
  });
});

describe("argument_ignored, an act number that overrides a year and chapter", () => {
  it("says which act is shown and what was not used, in a reader's words", () => {
    const t =
      "act_id 812 names Laws 1997, ch. 4; the year_or_slug=1998, chapter=5 given with it name another act and were not used. Leave out act_id to find the act by year and chapter or bill.";
    const r = readerText("argument_ignored", t);
    expect(r).toBe(
      "The act shown is Laws 1997, ch. 4, the act the link named by its number in the index; the year and chapter given with it name another act and were not used.",
    );
    expect(r).not.toMatch(AGENT_WORDS);
  });
});

describe("effective_uncertain, a change made again by a later act", () => {
  it("reads as the server writes it, with no field names, the special session written out", () => {
    const t =
      "Laws 1997, 2nd S.S., ch. 4 amended Laws 1997, ch. 220 (SB1446) and made its change again: the earlier act's change is shown with the date as enacted and, beside it, the date as amended.";
    expect(readerText("effective_uncertain", t)).toBe(t.replace("2nd S.S.,", "2nd Special Session,"));
    expect(t).not.toMatch(AGENT_WORDS);
  });
});

describe("snapshot_gap, a diff's newer text captured early", () => {
  it("gives the days in words", () => {
    const t =
      "The 1999 text of 28-3154 was captured on 1999-11-11, before Laws 1999, ch. 14 took effect (2000-01-01), so it does not show what that act changed, and this diff leaves it out.";
    const r = readerText("snapshot_gap", t);
    expect(r).not.toMatch(/\d{4}-\d\d-\d\d/);
    expect(r).toContain("Laws 1999, ch. 14");
    expect(r).not.toMatch(AGENT_WORDS);
  });
});

describe("no_snapshot, where a section none holds came from", () => {
  it("names no tool and gives its days in words", () => {
    const t =
      "No compilation snapshot holds 15-817. Acts that cite it are listed by get_section_history. Per get_section_history, 15-817 was added by Laws 2006, ch. 358, § 1, effective 2006-09-21; the same act repealed it from 2011-07-01.";
    const r = readerText("no_snapshot", t);
    expect(r).toContain("Its history shows that 15-817 was added by Laws 2006, ch. 358, § 1, effective Sep 21, 2006");
    expect(r).not.toMatch(/\d{4}-\d\d-\d\d/);
    expect(r).not.toMatch(AGENT_WORDS);
  });
});

describe("field names in served notes", () => {
  it("words a move's never-took-effect note", () => {
    const t = readerText(
      "never_took_effect",
      "Laws 1998, 3rd S.S., ch. 1 (HB2003), sec. 53 (renumber_in, to take effect January 1, 1999) was repealed by Laws 1998, 4th S.S., ch. 2, in effect May 1, 1998",
    );
    expect(t).toContain("sec. 53 (renumbered to this number, to take effect January 1, 1999)");
    expect(t).not.toMatch(/renumber_in/);
  });
});

describe("end_unsettled", () => {
  it("is a warning with its own label, and its text reads as sent", () => {
    const text =
      "Laws 1979, ch. 145, sec. 38 repeals 43-130 by its own number, in effect July 21, 1979, while Title 43 was repealed as a whole; the earlier of the two ends is shown, and which one ended the section is not settled.";
    expect(LABEL.end_unsettled).toBe("End not settled");
    expect(kind({ code: "end_unsettled", text })).toBe("warn");
    expect(caveatLabel({ code: "end_unsettled", text })).toBe("End not settled");
    expect(readerText("end_unsettled", text)).toBe(text);
    expect(readerText("end_unsettled", text.replace("Laws 1979, ch.", "Laws 1979, 2nd S.S., ch."))).toContain(
      "Laws 1979, 2nd Special Session, ch. 145",
    );
  });
});

describe("date_settled", () => {
  it("is a note with its own label, its long text as sent", () => {
    const text = `Laws 1986, ch. 147 (HB2272), sec. 2: the date was read from the act's words, read by machine, not checked by a person: "${"x".repeat(1100)}"`;
    expect(caveatLabel({ code: "date_settled", text })).toBe("Date read from the act's words");
    expect(kind({ code: "date_settled", text })).toBe("note");
    expect(readerText("date_settled", text)).toBe(text);
  });
});
