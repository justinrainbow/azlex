import { describe, expect, it } from "vitest";
import { OUTCOME, sponsorSep } from "../src/components/BillFile.tsx";

describe("between a bill file's sponsors", () => {
  it("takes a semicolon where a linked name is surname first", () => {
    expect(
      sponsorSep([
        { name: "BARR", member: "Barr, Burton", person_id: "p1" },
        { name: "GUTIERREZ", member: null, person_id: null },
      ]),
    ).toBe("; ");
  });
  it("keeps a comma otherwise, and reads an unlinked row's printed name", () => {
    expect(
      sponsorSep([
        { name: "BARR", member: "Barr, Burton", person_id: null },
        { name: "MEREDITH", member: null, person_id: null },
      ]),
    ).toBe(", ");
  });
});

describe("a bill file's outcome", () => {
  it("names a veto overridden as law", () => {
    expect(OUTCOME["veto overridden"]).toBe("Law over the governor's veto");
  });
});
