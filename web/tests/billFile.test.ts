import { describe, expect, it } from "vitest";
import { withPartyWords } from "../src/components/Votes.tsx";
import { actWords, journalWords, readerWords, sourceWords, vetoNote } from "../src/components/BillFile.tsx";

describe("bill file words", () => {
  it("names the reader", () => {
    expect(readerWords("Tesseract")).toBe("read by OCR");
    expect(readerWords("glm+deepseek")).toBe("read alike by two vision models");
    expect(readerWords("glm+floor_votes")).toBe("read by a vision model and matched to the journal's roll call");
  });
  it("puts the source in words, or keeps one it cannot read", () => {
    expect(sourceWords("house file 298897 p. 1, house form (Tesseract)")).toBe(
      "The House's file, page 1 (the house form), read by OCR.",
    );
    expect(sourceWords("senate file 1 p. 2, senate record (glm+deepseek), the tally glm+floor_votes")).toBe(
      "The Senate's file, page 2 (the senate record), read alike by two vision models.",
    );
    expect(sourceWords("something else")).toBe("something else");
  });
  it("says a journal check only where it does not agree", () => {
    expect(journalWords("agrees")).toBeNull();
    expect(journalWords("differs: the journal 57-0-3")).toBe(
      "The journal's roll call that day reads 57–0, 3 not voting.",
    );
    expect(journalWords("differs: the journal 33-8-None")).toBe("The journal's roll call that day reads 33–8.");
    expect(journalWords("no roll call that day")).toBe("No roll call in the journal that day.");
  });
  it("says an act check only where it disagrees", () => {
    expect(actWords("agrees")).toBeNull();
    expect(actWords("chapter differs")).toMatch(/differs from the act's/);
  });
});

describe("withPartyWords", () => {
  it("counts the votes with and against the member's party", () => {
    expect(withPartyWords({ with: 6817, against: 1346, ties: 31, party_unknown: 0 })).toBe(
      "Voted with most of their own party 6,817 times and against it 1,346; 31 were even splits in the party.",
    );
    expect(withPartyWords({ with: 0, against: 0, ties: 2, party_unknown: 5 })).toBeNull();
    expect(withPartyWords(undefined)).toBeNull();
  });
});

describe("a vetoed bill file's date", () => {
  it("takes the veto's date and source out of the notes", () => {
    expect(
      vetoNote([
        "the file dates its veto 1975-03-03 (house file 298897 p. 1, house form (Tesseract))",
        "pages out of order",
      ]),
    ).toEqual({
      date: "1975-03-03",
      source: "house file 298897 p. 1, house form (Tesseract)",
      rest: ["pages out of order"],
    });
    expect(vetoNote(["the file dates its veto 1980-04-01 (None)"])).toEqual({
      date: "1980-04-01",
      source: null,
      rest: [],
    });
    expect(vetoNote(["pages out of order"])).toEqual({ date: null, source: null, rest: ["pages out of order"] });
  });
});
