import { describe, expect, it } from "vitest";
import { sourceId, sourcesFinding, sourcesVitals } from "../src/routes/Sources.tsx";

describe("sources opening", () => {
  it("counts the sources and the second readings", () => {
    const sources = [{ name: "Arizona Revised Statutes, azleg.gov" }, { name: "Open States" }];
    const readers = [
      { reader: "glm-ocr", model: "zai-org/GLM-OCR", revision: null, images: 44328 },
      { reader: "deepseek-ocr-2", model: "deepseek-ai/DeepSeek-OCR-2", revision: null, images: 44494 },
      { reader: "deepseek-ocr-2-free", model: "deepseek-ai/DeepSeek-OCR-2", revision: null, images: 507 },
    ];
    expect(sourcesFinding(sources, readers)).toBe(
      "This build was made from 2 sources; scanned pages the OCR could not read cleanly were read again by 3 readers, a reading used only where two of them agree.",
    );
    expect(sourcesFinding(sources, [])).toBe("This build was made from 2 sources.");
    expect(sourcesFinding([], readers)).toBeNull();
    expect(sourcesVitals(sources, readers, 235).map((v) => [v.label, v.value, v.note])).toEqual([
      ["Sources", "2", "listed in the build's manifest"],
      ["Second readers", "3", "2 models"],
      ["Images re-read", "89,329", "counted once for each reader"],
      ["Ballot measures", "235", "whose votes come from second readings"],
    ]);
    expect(sourceId("Arizona Session Laws, 1912-present (Arizona Memory Project)")).toBe(
      "source-arizona-session-laws-1912-present-arizona-memory-project",
    );
  });
});
