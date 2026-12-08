import { describe, expect, it } from "vitest";
import {
  councilMark,
  datesInWords,
  printedDate,
  voteDate,
  effectiveKindWords,
  latestRegularSession,
  licenseWords,
} from "../src/format.ts";

describe("printedDate", () => {
  it("sets a printed date in the page's form", () => {
    expect(printedDate("JANUARY 9 2023")).toBe("January 9, 2023");
    expect(printedDate("Jan. 09, 1999")).toBe("Jan 9, 1999");
    expect(printedDate("the ninth of January")).toBe("the ninth of January");
    expect(printedDate(null)).toBe("");
  });
});

describe("datesInWords", () => {
  it("puts an index sentence's machine dates in the reader's words and leaves the rest", () => {
    expect(datesInWords("the Senate journal records its vote of 2008-06-16 (16-8, page 420)")).toBe(
      "the Senate journal records its vote of Jun 16, 2008 (16-8, page 420)",
    );
    expect(datesInWords("no date here, 2008")).toBe("no date here, 2008");
  });
});

describe("councilMark", () => {
  it("puts Legislative Council's effective-date codes in words", () => {
    expect(councilMark("Legislative Council's Table of Sections Affected: E (5/3/17)")).toBe(
      "Legislative Council's table marks it an emergency measure, effective May 3, 2017.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: G (RET)")).toBe(
      "Legislative Council's table marks it effective on the general date, retroactive.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: COND")).toBe(
      "Legislative Council's table marks it conditional.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: C")).toBe(
      "Legislative Council's table marks it conditional.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: G(RET)(P105)")).toBe(
      "Legislative Council's table marks it effective on the general date, retroactive, under Proposition 105 (voter protection).",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: P108 (4/1/15)")).toBe(
      "Legislative Council's table marks it under Proposition 108 (a two-thirds vote), effective Apr 1, 2015.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: 1/1/23*")).toBe(
      "Legislative Council's table marks it effective Jan 1, 2023, footnoted in the table.",
    );
    expect(councilMark("Legislative Council's Table of Sections Affected: 12/31/99")).toBe(
      "Legislative Council's table marks it effective Dec 31, 1999.",
    );
  });
  it("leaves the act's own sentence alone", () => {
    expect(councilMark("Sections 1 and 2 of this act are effective retroactively to July 1, 1994.")).toBeNull();
    expect(councilMark(null)).toBeNull();
  });
});

describe("voteDate", () => {
  it("puts a machine date in words and gives a printed date its comma back", () => {
    expect(voteDate("2025-05-12")).toBe("May 12, 2025");
    expect(voteDate("May 12 2025")).toBe("May 12, 2025");
    expect(voteDate("May 12, 2025")).toBe("May 12, 2025");
    expect(voteDate("Sept. 3 1999")).toBe("Sept. 3, 1999");
    expect(voteDate(null)).toBeNull();
  });
  it("keeps a day no calendar has as printed, never rolling it over or throwing", () => {
    expect(voteDate("2008-02-30")).toBe("2008-02-30");
    expect(voteDate("2008-13-01")).toBe("2008-13-01");
    expect(voteDate("2008-02-29")).toBe("Feb 29, 2008");
    expect(datesInWords("passed 2009-02-29 and 2009-03-01")).toBe("passed 2009-02-29 and Mar 1, 2009");
  });
});

describe("effectiveKindWords", () => {
  it("puts the index's effective-date kinds in the reader's words, and says nothing for the general date", () => {
    expect(effectiveKindWords("emergency")).toBe("emergency clause");
    // a revenue act's two-thirds vote (art. IX, sec. 22) is no emergency clause, though it too took effect when signed
    expect(
      effectiveKindWords("emergency", "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)"),
    ).toBe("on signature: two-thirds vote, Ariz. Const. art. IX, § 22");
    expect(effectiveKindWords("stated", "two-thirds")).toBe("the date the act states");
    expect(effectiveKindWords("stated")).toBe("the date the act states");
    expect(effectiveKindWords("conditional")).toBe("on a condition");
    expect(effectiveKindWords("rejected")).toBe("rejected by the voters");
    expect(effectiveKindWords("not_on_ballot")).toBe("never put to the voters");
    expect(effectiveKindWords("retroactive")).toBe("retroactive");
    expect(effectiveKindWords("general")).toBeNull();
    expect(effectiveKindWords(null)).toBeNull();
  });
});

describe("latestRegularSession", () => {
  it("picks the newest regular session from the manifest's list, past any special session after it", () => {
    const manifest = {
      sessions_with_acts: [
        { slug: "56th-legislature-2nd-regular-session" },
        { slug: "57th-legislature-1st-regular-session" },
        { slug: "57th-legislature-1st-special-session" },
      ],
    };
    expect(latestRegularSession(manifest)).toBe("57th-legislature-1st-regular-session");
    expect(latestRegularSession({})).toBeNull();
    expect(latestRegularSession(null)).toBeNull();
  });
});

describe("licenseWords", () => {
  it("puts the data licence's code in words, linked where it has a text", () => {
    expect(licenseWords("CC0-1.0")).toEqual({
      words: "CC0 1.0, a public-domain dedication",
      href: "https://creativecommons.org/publicdomain/zero/1.0/",
    });
    expect(licenseWords("ODbL-1.0")).toEqual({ words: "ODbL-1.0", href: null });
    expect(licenseWords(null).words).toBe("a licence the build does not name");
  });
});

import { countMoment, when } from "../src/format.ts";

describe("countMoment", () => {
  it("words the index's stamp on Arizona's clock, and is null without a time of day", () => {
    expect(countMoment("2026-11-12T09:06:28-07:00")).toBe("Nov 12, 2026 at 9:06 am, Arizona time");
    expect(countMoment("2026-11-12T18:30:00-07:00")).toBe("Nov 12, 2026 at 6:30 pm, Arizona time");
    expect(countMoment("2026-11-12")).toBeNull();
    // another offset is moved to Arizona time (UTC-7 all year)
    expect(countMoment("2026-11-12T16:06:00Z")).toBe("Nov 12, 2026 at 9:06 am, Arizona time");
    expect(countMoment("2026-11-13T02:30:00-05:00")).toBe("Nov 13, 2026 at 12:30 am, Arizona time");
    expect(countMoment(null)).toBeNull();
  });
});

import { signedWithLetter } from "../src/format.ts";

describe("an item-veto letter and the act it is filed under", () => {
  it("agree when the letter is dated within three days of the signing", () => {
    expect(signedWithLetter("July 18 1992", "1992-07-18")).toBe(true);
    expect(signedWithLetter("December 20 2001", "2001-12-19")).toBe(true);
    expect(signedWithLetter("May 29, 1998", "1998-06-01")).toBe(true);
  });
  it("do not when the dates are weeks apart, or one is not read", () => {
    expect(signedWithLetter("July 1 1943", "1943-03-19")).toBe(false);
    expect(signedWithLetter("June 28 1989", null)).toBe(false);
    expect(signedWithLetter(null, "1989-06-28")).toBe(false);
  });
});

describe("when", () => {
  it("names Arizona time whatever the reader's zone", () => {
    expect(when("2026-11-12T16:06:00Z")).toBe("Nov 12, 2026, 9:06 AM, Arizona time");
    expect(when(null)).toBe("not recorded");
    expect(when("2027-03-01")).toBe("Mar 1, 2027");
  });
});

describe("webHref", () => {
  it("links only a web address", async () => {
    const { webHref } = await import("../src/format.ts");
    expect(webHref("https://www.azleg.gov/x.pdf")).toBe("https://www.azleg.gov/x.pdf");
    expect(webHref("javascript:alert(1)")).toBeUndefined();
    expect(webHref(null)).toBeUndefined();
  });
});

describe("dates a table prints that no calendar has", () => {
  it("keeps them as printed", async () => {
    const { tableDates, whenDay } = await import("../src/format.ts");
    expect(councilMark("Legislative Council's Table of Sections Affected: E (25/50/75)")).toBe(
      "Legislative Council's table marks it an emergency measure, effective 25/50/75.",
    );
    expect(tableDates("effective 2/30/08 and 3/1/08")).toBe("effective 2/30/08 and Mar 1, 2008");
    expect(whenDay("2026-11-16T20:30:00Z")).toBe("Nov 16, 2026");
    // a date alone is its calendar day, not midnight UTC moved to the day before in Arizona
    expect(whenDay("2027-03-01")).toBe("Mar 1, 2027");
  });
});

describe("Council's four-digit years", () => {
  it("keeps a year of four digits as printed, not as a century's two", async () => {
    const { councilMark: mark } = await import("../src/format.ts");
    expect(mark("Legislative Council's Table of Sections Affected: E (12/31/0000)")).toBe(
      "Legislative Council's table marks it an emergency measure, effective 12/31/0000.",
    );
  });
});

describe("resultUnknown", () => {
  it("is a measure with no kind, no date, uncertain and a note", async () => {
    const { resultUnknown } = await import("../src/routes/Act.tsx");
    const note = "The index holds no result for this measure: whether the voters approved it is not known.";
    expect(
      resultUnknown({ effective_kind: null, effective_date: null, effective_uncertain: 1, effective_note: note }),
    ).toBe(true);
    expect(
      resultUnknown({ effective_kind: "general", effective_date: null, effective_uncertain: 1, effective_note: note }),
    ).toBe(false);
    expect(
      resultUnknown({ effective_kind: null, effective_date: null, effective_uncertain: 0, effective_note: null }),
    ).toBe(false);
  });
});
