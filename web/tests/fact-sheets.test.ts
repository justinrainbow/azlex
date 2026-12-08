import { describe, expect, it } from "vitest";
import { hasFactSheets, sheetParagraphs, stageWords } from "../src/components/FactSheets.tsx";

describe("the staff's fact sheets", () => {
  it("are offered for the 44th to 47th Legislatures only", () => {
    expect(hasFactSheets("44th-legislature-1st-regular-session")).toBe(true);
    expect(hasFactSheets("47th-legislature-2nd-regular-session")).toBe(true);
    expect(hasFactSheets("43rd-legislature-2nd-regular-session")).toBe(false);
    expect(hasFactSheets("48th-legislature-1st-regular-session")).toBe(false);
    expect(hasFactSheets("")).toBe(false);
  });
  it("say a file's tail in words: a committee's code as printed, a stage, or both", () => {
    expect(stageWords("jud")).toBe("For the JUD committee");
    expect(stageWords("scmnrae")).toBe("For the NRAE committee");
    expect(stageWords("sjr_nrae_revised")).toBe("For the NRAE committee, revised");
    expect(stageWords("caucuscow")).toBe("Caucus and COW");
    expect(stageWords("aph")).toBe("As passed the House");
    expect(stageWords("astransmittedtogovernor")).toBe("As transmitted to the Governor");
    expect(stageWords("gov-approp")).toBe("For the GOV and APPROP committees");
    expect(stageWords("k-12ed_caucus-floor")).toBe("For the K-12ED committee, caucus and floor");
    expect(stageWords("scr_fin_strikermemo2")).toBe("For the FIN committee, second strike-everything amendment memo");
    expect(stageWords("trans_asenacted")).toBe("For the TRANS committee, as enacted");
    expect(stageWords("failedtopass")).toBe("Failed to pass");
    // a committee whose code starts like a bill type keeps it
    expect(stageWords("hs")).toBe("For the HS committee");
  });
  it("break a sheet into its header, headings and paragraphs", () => {
    const text =
      "Assigned to JUD FOR\nCOMMITTEE\nARIZONA STATE SENATE\nFACT SHEET FOR S.B. 1001\n++ summoning jurors: judicial\ndistricts Purpose ++\n Stipulates\nhow jury commissioners draw\njuries.\n++Background ++\n The\njury commissioner prepares\na list.\n\nJurors are selected\ncountywide.";
    expect(sheetParagraphs(text)).toEqual([
      { kind: "head", text: "Assigned to JUD FOR\nCOMMITTEE\nARIZONA STATE SENATE\nFACT SHEET FOR S.B. 1001" },
      { kind: "heading", text: "summoning jurors: judicial districts Purpose" },
      { kind: "body", text: "Stipulates how jury commissioners draw juries." },
      { kind: "heading", text: "Background" },
      { kind: "body", text: "The jury commissioner prepares a list." },
      { kind: "body", text: "Jurors are selected countywide." },
    ]);
  });
  it("run a House sheet's hard-wrapped lines together, its header lines kept", () => {
    const text =
      "House of Representatives\nHB\n2001\nschools; energy cost savings\nCaucus and COW\nHB 2001\nremoves the need for retaining an independent engineer when school districts\nare contracting for energy saving measures.\n\nProvisions of the Proposed Strike-\nEverything Amendment\n\nCreates a 13-member Committee to study issues relating to vocational\nand technological education.";
    expect(sheetParagraphs(text)).toEqual([
      {
        kind: "head",
        text: "House of Representatives\nHB\n2001\nschools; energy cost savings\nCaucus and COW\nHB 2001 removes the need for retaining an independent engineer when school districts are contracting for energy saving measures.",
      },
      { kind: "head", text: "Provisions of the Proposed Strike-\nEverything Amendment" },
      {
        kind: "body",
        text: "Creates a 13-member Committee to study issues relating to vocational and technological education.",
      },
    ]);
  });
});
