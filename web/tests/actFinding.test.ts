import { describe, expect, it } from "vitest";
import { actFinding, actsFinding, changedSections, signedHow } from "../src/routes/Act.tsx";

describe("an act's finding", () => {
  it("counts each section once, by what the act did to it", () => {
    const changes = [
      { section: "13-4517", action: "amend" },
      { section: "13-4517", action: "amend" },
      { section: "13-4518", action: "amend" },
      { section: "13-4519", action: "add" },
      { section: "13-4520", action: "repeal" },
    ];
    expect(actFinding(changes)).toBe("It amended 2 sections of the Arizona Revised Statutes, added 1 and repealed 1.");
    expect(changedSections(changes)).toBe(4);
    expect(actFinding([{ section: "42-18054", action: "amend" }])).toBe(
      "It amended one section of the Arizona Revised Statutes.",
    );
  });

  it("a long act's cut list: its total, and that the list is cut", () => {
    const first = Array.from({ length: 200 }, (_, i) => ({ section: `13-${i}`, action: "add" }));
    expect(actFinding(first, 841)).toBe(
      "It made 841 changes to the Arizona Revised Statutes; the first 200 are listed below.",
    );
    expect(actFinding(first.slice(0, 2), 2)).toBe("It added 2 sections of the Arizona Revised Statutes.");
  });

  it("says nothing where it names no section", () => {
    expect(actFinding([])).toBeNull();
    expect(actFinding([{ section: null, action: "amend" }])).toBeNull();
  });
  it("says the count is of the sections read when some were not", () => {
    const changes = [{ section: "13-4517", action: "amend" }];
    expect(actFinding(changes, 1, { read: 3, total: 5 })).toBe(
      "In the 3 of its 5 sections that could be read, it amended one section of the Arizona Revised Statutes.",
    );
    expect(actFinding(changes, 1, { read: 5, total: 5 })).toBe(
      "It amended one section of the Arizona Revised Statutes.",
    );
  });
});

describe("the acts list's finding", () => {
  it("counts kinds only when the whole list is held", () => {
    expect(actsFinding(252, null, null)).toBe(
      "252 acts and measures in all; the list below is in parts of 200, in chapter order.",
    );
    expect(actsFinding(4, ["act", "act", "resolution", "measure"], 2)).toBe(
      "2 acts, 1 resolution and 1 ballot measure, across 2 sessions.",
    );
    expect(actsFinding(1, ["act"], 1)).toBe("1 act.");
    expect(actsFinding(0, [], null)).toBeNull();
  });
});

describe("where an act's signing date comes from", () => {
  it("says nothing for the page's own OCR and names the rest", () => {
    expect(signedHow("ocr")).toBeNull();
    expect(signedHow(null)).toBeNull();
    expect(
      signedHow(
        "the print's approval day read against other records: the print reads March 28, 1958, a 3 read as 8 where the filing line gives the day",
      ),
    ).toBe("corrected from other records");
    expect(signedHow("read by glm-ocr+deepseek-ocr-2")).toBe("read by two machine readers");
    expect(signedHow("the Senate journal's history of bills, p. 879")).toBe("from the Senate journal");
    expect(
      signedHow(
        "the Governor's action as apps.azleg.gov, LegiScan, Open States and the Secretary of State's filings agree on it",
      ),
    ).toBe("from other records");
  });
});
