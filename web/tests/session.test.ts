import { describe, expect, it } from "vitest";
import {
  journalPageOf,
  noRosterWords,
  officialNote,
  recessNote,
  recessWords,
  regularYear,
} from "../src/routes/Session.tsx";

describe("recessWords", () => {
  it("gives a recess's span in words", () => {
    expect(recessWords({ began: "1927-02-05", ended: "1927-03-01" })).toBe("Feb 5, 1927 to Mar 1, 1927");
    expect(recessWords({ began: "1927-02-05", ended: null })).toBe("from Feb 5, 1927");
    expect(recessWords({ began: null, ended: null })).toBe("dates not read");
  });
});

describe("recessNote", () => {
  it("keeps only what the note adds to the dates", () => {
    expect(recessNote("Recessed March 13 to March 18, 1927; reconvened Friday, March 18")).toBe(
      "reconvened Friday, March 18",
    );
    expect(recessNote("Recessed March 13 to March 18, 1927")).toBeNull();
    expect(recessNote("for the flood")).toBe("for the flood");
    expect(recessNote(null)).toBeNull();
  });
});

describe("journalPageOf", () => {
  it("links an Arizona Memory item and page", () => {
    expect(journalPageOf("38778 p3")).toEqual({ href: "https://azmemory.azlibrary.gov/nodes/view/38778", page: 3 });
    expect(journalPageOf("38778")).toEqual({ href: "https://azmemory.azlibrary.gov/nodes/view/38778", page: null });
    expect(journalPageOf(null)).toBeNull();
    expect(journalPageOf("volume/p0012")).toBeNull();
  });
});

describe("officialNote", () => {
  it("keeps what the note says of the person", () => {
    expect(officialNote("Division 1, Department B")).toBe("Division 1, Department B");
    expect(officialNote("resigned effective 7/21/06")).toBe("resigned effective 7/21/06");
    expect(
      officialNote("Addresses as given are the home addresses. Official mail should be addressed to Washington, D.C."),
    ).toBeNull();
    expect(officialNote(null)).toBeNull();
  });
});

describe("a session the index holds no row for", () => {
  it("takes a regular session's year from its slug", () => {
    expect(regularYear("58th-legislature-1st-regular-session")).toBe(2027);
    expect(regularYear("57th-legislature-2nd-regular-session")).toBe(2026);
    expect(regularYear("2nd-legislature-1st-regular-session")).toBe(1915);
    expect(regularYear("1st-legislature-1st-regular-session")).toBeUndefined();
    expect(regularYear("45th-legislature-4th-special-session")).toBeUndefined();
  });
  it("says a coming legislature's roster is not read yet, and names its election", () => {
    const coming = noRosterWords("58th-legislature-1st-regular-session");
    expect(coming.text).toMatch(/^No roster is held for this session yet\./);
    expect(coming.election).toBe(2026);
    expect(noRosterWords("12th-legislature-1st-special-session")).toEqual({
      text: "No roster or officials list is held for this session.",
      election: null,
    });
  });
});
