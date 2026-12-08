import { describe, expect, it } from "vitest";
import {
  aboutBill,
  committeeTally,
  countParts,
  recommendationName,
  committeeOutcome,
  codeName,
  readerNote,
  type CommitteeVote,
} from "../src/components/CommitteeVotes.tsx";
import { committeeTitle } from "../src/components/CommitteeVotes.tsx";

const v = (motion: string) => ({ session_slug: "", year: 2002, chamber: "senate", committee: "Judiciary", motion });

describe("committee votes", () => {
  it("reads each chamber's counts", () => {
    expect(countParts({ chamber: "house", counts: "7-1-0-2", ayes: 7, nays: 1 })).toEqual({
      ayes: 7,
      nays: 1,
      rest: [[2, "absent"]],
    });
    expect(committeeTally({ chamber: "senate", counts: "6-2-1", ayes: 6, nays: 2 } as CommitteeVote)).toBe(
      "6 aye, 2 nay, 1 not voting",
    );
  });

  it("names the motion, not the recommendation the reading gave an amendment", () => {
    expect(
      recommendationName({
        recommendation: "DPA",
        motion: "Senator Bee moved H.B. 2036 be returned with an AS AMENDED, DO PASS recommendation.",
      }),
    ).toBe("Do pass amended");
    expect(
      recommendationName({
        recommendation: "DPA",
        motion: "Senator Bradley moved the 17-line Bradley amendment dated 02/05/14 be ADOPTED.",
      }),
    ).toBe("Adopt an amendment");
    expect(
      recommendationName({
        motion: "Question was called on the motion that SB1237 is constitutional and in proper form.",
      }),
    ).toBe("Constitutional and in proper form");
    expect(recommendationName({ motion: "Senator Harper moved to suspend the deadline rules for amendments." })).toBe(
      "Other motion",
    );
  });

  it("names the clerks' codes and reads a printed FAILED as the result", () => {
    expect(recommendationName({ recommendation: "AMEND C&P", motion: "" })).toBe(
      "Constitutional and in proper form, as amended",
    );
    // 2011 HB2275, House GOV 1-7: the motion was do pass amended, and it failed
    expect(recommendationName({ recommendation: "DPA" })).toBe("Do pass amended");
    expect(committeeOutcome({ recommendation: "DPA", outcome: "failed" })).toBe("failed");
    // a 1997 bill status page prints FAILED where the motion would be
    expect(recommendationName({ recommendation: "FAILED" })).toBe("Motion not printed");
    expect(committeeOutcome({ recommendation: "FAILED" })).toBe("failed");
    expect(committeeOutcome({ recommendation: "DP" })).toBeUndefined();
    expect(codeName("DPA ON RECON")).toBe("Do pass amended, on reconsideration");
    expect(codeName("C&P ON REREF")).toBe("Constitutional and in proper form, rereferred");
    expect(codeName("DP/PFC")).toBe("Do pass; proper for consideration");
    // not on azleg.gov's abbreviations page: as printed
    expect(codeName("HELD INDEF")).toBe("HELD INDEF");
    expect(codeName("DP W/MIN RPT")).toBe("DP W/MIN RPT");
    // said once above the table, not on each row
    expect(readerNote("read from the report's Committee Action table (OCR of a scanned page)")).toBeNull();
  });

  it("leaves out roll calls filed under the wrong bill", () => {
    expect(aboutBill(v("Senator Bee moved HB 2467 be returned with a DO PASS recommendation."), "HB2467")).toBe(true);
    expect(aboutBill(v("Senator Rios moved H.B. 2283 be returned with a DO PASS recommendation."), "HB2467")).toBe(
      false,
    );
    expect(
      aboutBill(
        v("Senator Bee moved that the Judiciary Committee recommend the CONFIRMATION of Tracey Paz Gotsis"),
        "HB2467",
      ),
    ).toBe(false);
    expect(aboutBill(v("Senator Lopez moved his amendment dated 2/25/97 be adopted."), "SB1001")).toBe(true);
  });
});

describe("committee vote notes", () => {
  it("shows a note a reader needs and leaves out where the motion sat", () => {
    expect(readerNote("the minutes print the motion FAILED by 9-0-0")).toBe(
      "The minutes print the motion FAILED by 9-0-0.",
    );
    expect(readerNote("under the heading of SB1393")).toBeNull();
    expect(readerNote(undefined)).toBeNull();
    expect(
      readerNote(
        "azleg.gov's bill status roll call (hb2032.hrules.1.htm); committee by its printed code; undated: the bill's status overview has no row with its counts",
      ),
    ).toBe("No date found: the bill's status overview has no row with its counts.");
    expect(
      readerNote(
        "azleg.gov's bill status roll call (sb1003.sgov.1.htm); committee code GOV, named by the Legislature's minutes filed under it",
      ),
    ).toBeNull();
  });

  it("says how a roll call's committee was named, under its name", async () => {
    const { committeeNote } = await import("../src/components/CommitteeVotes.tsx");
    expect(
      committeeNote(
        "azleg.gov's bill status roll call (sb1003.sgov.1.htm); committee code GOV, named by the Legislature's minutes filed under it",
      ),
    ).toBe("printed as GOV");
    expect(
      committeeNote("azleg.gov's bill status roll call (hb2032.hrules.1.htm); committee by its printed code"),
    ).toBe("code as printed");
    expect(committeeNote("the minutes print the motion FAILED by 9-0-0")).toBeNull();
    expect(committeeNote(undefined)).toBeNull();
  });
});

describe("committeeTitle", () => {
  it("lowers the small words the minutes' index capitalised, and leaves the rest", () => {
    expect(committeeTitle("Public Safety And Human Services")).toBe("Public Safety and Human Services");
    expect(committeeTitle("Committee Of The Whole")).toBe("Committee of the Whole");
    expect(committeeTitle("Appropriations")).toBe("Appropriations");
    expect(committeeTitle("Ways and Means")).toBe("Ways and Means");
  });
});

describe("a bill status FAILED row, builds from 2026-12-06", () => {
  it("names the motion as not printed", () => {
    expect(
      recommendationName({
        recommendation: undefined,
        outcome: "failed",
        notes: "azleg.gov's bill status roll call (hb2001.hhs.1.htm); committee by its printed code",
      }),
    ).toBe("Motion not printed");
    expect(recommendationName({ recommendation: undefined, outcome: "failed", notes: "the minutes" })).toBe(
      "Other motion",
    );
  });
});
