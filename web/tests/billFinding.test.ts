import { describe, expect, it } from "vitest";
import { billFinding, overridden, versionTitle } from "../src/routes/Bill.tsx";
import { printedDay } from "../src/format.ts";

describe("a bill's finding", () => {
  it("says the act it became, how it was signed and its roll calls", () => {
    expect(billFinding({ act: { label: "Laws 2023, ch. 133", signed: "2023-05-11" }, rollCalls: 4 })).toBe(
      "It became law as Laws 2023, ch. 133, signed May 11, 2023; the record holds 4 floor roll calls on it.",
    );
    expect(
      billFinding({ act: { label: "Laws 2005, ch. 2", withoutSignature: true }, vetoedSectionCount: 2, rollCalls: 1 }),
    ).toBe(
      "It became law as Laws 2005, ch. 2 without the governor's signature, 2 sections vetoed; the record holds one floor roll call on it.",
    );
  });

  it("a veto, or neither held", () => {
    expect(billFinding({ vetoDates: ["2023-02-16"], rollCalls: 0 })).toBe("The governor vetoed it on Feb 16, 2023.");
    expect(billFinding({ rollCalls: 0 })).toBe("No act or veto of this session is held for it.");
    expect(billFinding({ rollCalls: 0, pending: true })).toBe(
      "The session has not ended, so no act or veto is held for it yet.",
    );
  });

  it("reads a veto letter's printed date as a day, and leaves one it cannot read", () => {
    expect(printedDay("February 16 2023")).toBe("2023-02-16");
    expect(printedDay("Feb. 3, 1997")).toBe("1997-02-03");
    expect(printedDay("February 30 2023")).toBe("February 30 2023");
    expect(printedDay("sometime in May")).toBe("sometime in May");
  });
});

import { itemVetoOnly, vetoFinding, vetoRows } from "../src/routes/Documents.tsx";

describe("a veto's finding", () => {
  it("the letter's day and addressee, an item veto, a journal-only veto", () => {
    expect(vetoFinding({ date: "February 16 2023", addressee: "President Petersen", kind: "letter" }, false)).toBe(
      "The governor vetoed it on Feb 16, 2023, in a letter to President Petersen.",
    );
    expect(vetoFinding({ date: "2005-04-20", addressee: "Dear Speaker Weiers:", kind: "letter" }, true)).toBe(
      "The governor struck items of it and signed the rest on Apr 20, 2005, in a letter to Speaker Weiers.",
    );
    expect(vetoFinding({ date: null, kind: "journal" }, false)).toBe(
      "The governor vetoed it; only the journal's history of bills records it.",
    );
    expect(vetoFinding(undefined, false)).toBeNull();
  });
  it("a bill the session laws print in full, with no letter", () => {
    expect(vetoFinding({ date: null, kind: "bill_printed" }, false)).toBe(
      "The governor vetoed it; no letter of it is held, but the session laws print the bill in full.",
    );
  });
});

describe("the vetoes a list shows", () => {
  const s = "14th-legislature-1st-regular-session";
  it("a printed bill is listed only where no letter of it is held", () => {
    const rows = [
      { session_slug: s, bill: "HB205", kind: "letter" },
      { session_slug: s, bill: "HB205", kind: "bill_printed" },
      { session_slug: s, bill: "HB32", kind: "bill_printed" },
    ];
    expect(vetoRows(rows).map((v) => `${v.bill} ${v.kind}`)).toEqual(["HB205 letter", "HB32 bill_printed"]);
  });
  it("a printed bill's row does not undo an item veto, nor make one", () => {
    expect(
      itemVetoOnly([
        { line_item: true, kind: "letter" },
        { line_item: false, kind: "bill_printed" },
      ]),
    ).toBe(true);
    expect(itemVetoOnly([{ line_item: false, kind: "bill_printed" }])).toBe(false);
  });
});

describe("a bill's title from its versions", () => {
  it("the latest version's short title, capitalised", () => {
    expect(versionTitle([{ title: "old words" }, { bill_title: "permanent early voting list", title: "x" }])).toBe(
      "Permanent early voting list",
    );
    expect(versionTitle([{ title: null }])).toBeNull();
    expect(versionTitle([])).toBeNull();
  });
});

describe("a bill passed over a veto", () => {
  it("says so in the finding, without a signing date", () => {
    expect(
      billFinding({ act: { label: "Laws 1980, ch. 38", signed: "1980-04-15", overridden: true }, rollCalls: 4 }),
    ).toBe("It became law over the governor's veto as Laws 1980, ch. 38; the record holds 4 floor roll calls on it.");
  });
  it("is known from the file, or from both chambers' passed overrides", () => {
    expect(overridden([], [{ outcome: "veto overridden" }])).toBe(true);
    const senate = { chamber: "senate", motion: "veto override", outcome: "passed" };
    expect(overridden([senate])).toBe(false);
    expect(overridden([senate, { chamber: "house", motion: "veto override", outcome: "passed" }])).toBe(true);
    expect(overridden([senate, { chamber: "house", motion: "veto override", outcome: "failed" }])).toBe(false);
  });
});

describe("billFinding, a veto only the bill file records", () => {
  it("says the file records it, with its date", async () => {
    const { fileVeto } = await import("../src/routes/Bill.tsx");
    const f = fileVeto([{ outcome: "vetoed", notes: ["the file dates its veto 1975-05-23 (house form (Tesseract))"] }]);
    expect(f).toEqual({ date: "1975-05-23" });
    expect(billFinding({ fileVeto: f, rollCalls: 3 })).toBe(
      "The governor vetoed it on May 23, 1975, as its bill file records (no veto letter is held); the record holds 3 floor roll calls on it.",
    );
    expect(fileVeto([{ outcome: "signed", notes: [] }])).toBeNull();
  });
});
