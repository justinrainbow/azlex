import { describe, expect, it } from "vitest";
import { measureQuery, partWords } from "../src/routes/Documents.tsx";

describe("a long message's parts", () => {
  it("numbers the part and says which characters it holds", () => {
    expect(partWords(0, 40_000, 82_166)).toBe("Part 1 of 3 (characters 1 to 40,000 of 82,166)");
    expect(partWords(80_000, 40_000, 82_166)).toBe("Part 3 of 3 (characters 80,001 to 82,166 of 82,166)");
  });
});

describe("a measure's subject as a bills search", () => {
  it("keeps the words a bill's short title would share", () => {
    expect(measureQuery("Arizona Medical Marijuana Act")).toBe("medical marijuana");
    expect(measureQuery("The Fair Wages and Healthy Families Act")).toBe("fair wages and healthy families");
    expect(measureQuery("Smart and Safe Arizona Act")).toBe("smart and safe arizona");
    expect(measureQuery("Minimum wage; increase")).toBe("minimum wage");
    expect(measureQuery(null)).toBeNull();
  });
});

import { addressedTo, itemVetoNotes, itemVetoOnly } from "../src/routes/Documents.tsx";

describe("a veto letter's page", () => {
  it("is an item veto's only where every letter held strikes items", () => {
    expect(itemVetoOnly([{ line_item: true }, { line_item: true }])).toBe(true);
    expect(itemVetoOnly([{ line_item: true }, { line_item: false }])).toBe(false);
    expect(itemVetoOnly([])).toBe(false);
  });
  it("leaves the vetoed-whole sentence off an item veto's notes", () => {
    const text =
      "Letters are OCR of the printed Session Laws; a bill number is as read. A vetoed bill is law only if the legislature passed it over the veto; the volumes print such acts with a chapter.";
    expect(itemVetoNotes([{ code: "ocr_text", text }])[0].text).toBe(
      "Letters are OCR of the printed Session Laws; a bill number is as read.",
    );
  });
  it("names whom the letter was written to, without its salutation", () => {
    expect(addressedTo("Dear Secretary Mahoney")).toBe("to Secretary Mahoney");
    expect(addressedTo("Dear Speaker Hull and President Rios:")).toBe("to Speaker Hull and President Rios");
    expect(addressedTo(null)).toBeNull();
  });
});
