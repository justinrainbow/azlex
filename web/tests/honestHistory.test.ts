// The two caveats of the honest-history change, from their exact texts: a section of an act the index lacks between
// sections it holds (2016 ch. 372 § 21), and a history that ends in a repeal while later compilations hold the
// section (15-751, repealed and enacted anew by 2000's Proposition 203).
import { describe, expect, it } from "vitest";
import { readerText } from "../src/caveats.ts";
import { kind } from "../src/components/Envelope.tsx";
import { missingSectionNote } from "../src/routes/Act.tsx";
import { sectionFinding } from "../src/routes/Section.tsx";

const REPEALED =
  "The history's last change is a repeal (Proposition 203 (2000 General)), but the compilations of 2001-2026 hold the section, so it was enacted again (an act that repeals and re-enacts a section on one date lists the repeal last), a later act put the repeal off or cancelled it, or an enactment is missing from the history; the text served is the compilations'.";

describe("a section the index holds no section of", () => {
  it("gives the between-sections sentence in a reader's words, without the list of sections", () => {
    const text =
      "The index holds no section 21 of this act; its sections: 1, 2, 3, 20, 22, 23 .... Section 21 falls between sections the index holds, so it may be on a page the split left out or misread, and the act's changes may still hold its change without a section number.";
    expect(missingSectionNote([{ code: "not_found", text }])).toBe(
      "Section 21 falls between sections the index holds, so its page may have been left out or misread when the volume was divided into sections; the act's list of changes may still hold its change without a section number.",
    );
  });
  it("gives a measure's or resolution's sentence as it stands", () => {
    const tail =
      "The numbers of a measure's or resolution's units can be those of the constitution's or statute's sections it amends, so a number between them need not be missing.";
    expect(
      missingSectionNote([
        { code: "not_found", text: `The index holds no section 4 of this act; its sections: 1, 2, 6. ${tail}` },
      ]),
    ).toBe(tail);
  });
  it("says nothing more past the act's last section", () => {
    expect(
      missingSectionNote([
        { code: "not_found", text: "The index holds no section 99 of this act; its sections: 1, 2." },
      ]),
    ).toBeNull();
    expect(missingSectionNote(undefined)).toBeNull();
  });
});

describe("a history that ends in a repeal while the compilations hold the section", () => {
  it("is a warning, and says the text shown rather than served", () => {
    expect(kind({ code: "repealed_but_compiled", text: REPEALED })).toBe("warn");
    const out = readerText("repealed_but_compiled", REPEALED);
    expect(out).toMatch(/; the text shown is the compilations'\.$/);
    expect(out).not.toMatch(/served/);
  });
  it("15-1639: the act that added it and named it for repeal is named once", () => {
    const events = [
      { year: 1988, chapter: "305", action: "add" },
      { year: 1988, chapter: "305", action: "repeal" },
    ];
    expect(sectionFinding(events, [1999, 2026], true)).toBe(
      "Added by Laws 1988, ch. 305, which also names it for repeal, yet later compilations still hold it; its text is held in 2 compilations, 1999 to 2026.",
    );
  });
  it("15-751: the finding names the measure and says the compilations after it still hold it", () => {
    const events = [{ year: 2001, chapter: "PROP-203", action: "repeal" }];
    const years = [1999, 2000, 2001, 2002, 2003, 2004, 2008, 2020, 2021, 2022, 2023, 2024, 2026];
    expect(sectionFinding(events, years, true)).toBe(
      "Proposition 203 (Laws 2001) names it for repeal, yet later compilations still hold it; its text is held in 13 compilations, 1999 to 2026.",
    );
    // without the caveat the repeal reads as before
    expect(sectionFinding(events, years)).toBe(
      "Proposition 203 (Laws 2001) names it for repeal; its text is held in 13 compilations, 1999 to 2026.",
    );
  });
});
