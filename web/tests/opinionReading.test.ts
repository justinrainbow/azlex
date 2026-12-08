import { describe, expect, it } from "vitest";
import { opinionPages, pageList, readWords } from "../src/routes/Opinions.tsx";

const o = { number: "62-1-L", node_id: "123", title: "Schools" } as Parameters<typeof opinionPages>[0];

describe("how an opinion's text was read", () => {
  it("says it in words", () => {
    expect(readWords("ocr")).toBe("Read by machine from the scan");
    expect(readWords("a human reviewer")).toBe("Read against the scan by a human reviewer");
    expect(readWords("pdf text layer")).toBe("The PDF's own text");
    expect(readWords(null)).toBeNull();
  });
  it("lists pages", () => {
    expect(pageList([3])).toBe("page 3");
    expect(pageList([2, 5])).toBe("pages 2 and 5");
    expect(pageList([1, 4, 6])).toBe("pages 1, 4 and 6");
  });
  it("finds this opinion's pages in a caveat's map, by number or node", () => {
    const caveats = [
      { code: "ocr_text", text: "…", low_pages: { "62-1-L": [5, 2] } },
      { code: "ocr_text", text: "…", reviewed_pages: { "123": [1] } },
    ];
    expect(opinionPages(o, caveats, "low_pages")).toEqual([2, 5]);
    expect(opinionPages(o, caveats, "reviewed_pages")).toEqual([1]);
    expect(opinionPages(o, [], "low_pages")).toEqual([]);
  });
});
