import { describe, expect, it } from "vitest";
import {
  actHeadWords,
  byBill,
  subjectChanged,
  subjectOf,
  versionName,
  type Version,
} from "../src/components/BillVersions.tsx";

const v = (over: Partial<Version>): Version => ({
  session_slug: "56th-legislature-1st-regular-session",
  year: 2023,
  bill: "HB2012",
  version: "p",
  version_name: "introduced",
  title: null,
  bill_title: null,
  act_head: null,
  sections_cited: [],
  url: null,
  wayback_url: null,
  timestamp: null,
  act_id: null,
  act_chapter: null,
  ...over,
});

describe("bill versions", () => {
  it("reads an act head's subject", () => {
    expect(subjectOf("amending section 15-183; relating to public schools.")).toBe("public schools");
    expect(subjectOf("AMENDING SECTION 1; RELATING TO THE DEPARTMENT OF INSURANCE.")).toBe("department of insurance");
    expect(subjectOf("amending section 1")).toBeNull();
  });

  it("flags a change of subject, not a change of sections", () => {
    const same = [
      v({ act_head: "amending sections 8-323 and 13-3101; relating to weapons." }),
      v({ version: "h", act_head: "amending section 13-3101; relating to weapons." }),
    ];
    expect(subjectChanged(same, 1)).toBe(false);
    const strike = [
      v({ act_head: "...; relating to real estate appraisers." }),
      v({ version: "s", act_head: "...; relating to massage therapy." }),
    ];
    expect(subjectChanged(strike, 1)).toBe(true);
    expect(subjectChanged(strike, 0)).toBe(false);
  });

  it("sets a shouted act head in sentence case", () => {
    expect(actHeadWords("AMENDING SECTION 13-3101, ARIZONA REVISED STATUTES; RELATING TO WEAPONS.")).toBe(
      "Amending section 13-3101, Arizona Revised Statutes; relating to weapons.",
    );
  });

  it("groups versions by bill, newest session first", () => {
    const g = byBill([
      v({ bill: "SB1", year: 2006, session_slug: "47th-legislature-2nd-regular-session" }),
      v({ bill: "HB2", version: "p" }),
      v({ bill: "HB2", version: "h" }),
    ]);
    expect(g.map((b) => [b[0].bill, b.map((x) => x.version).join("")])).toEqual([
      ["HB2", "ph"],
      ["SB1", "p"],
    ]);
    expect(versionName(v({ version_name: "house engrossed" }))).toBe("House engrossed");
  });
});
