import { describe, expect, it } from "vitest";
import { argumentWords, pagesWords, pamphletYear, textCut } from "../src/components/Pamphlet.tsx";

describe("pamphlet words", () => {
  it("names pages, argument counts and the year asked", () => {
    expect(pagesWords([3, 3])).toBe("page 3");
    expect(pagesWords([1, 5])).toBe("pages 1–5");
    expect(pagesWords(null)).toBeNull();
    expect(argumentWords(2, "for")).toBe("2 arguments for");
    expect(argumentWords(1, "against")).toBe("1 argument against");
    expect(argumentWords(0, "against")).toBe("no arguments against");
    expect(argumentWords(null, "against")).toBe("the arguments against not counted");
    expect(pamphletYear(1950, true)).toBe("1950 Special");
    expect(pamphletYear(2024, false)).toBe("2024");
  });
});

describe("textCut", () => {
  it("says the measure's text is cut where the part runs longer than the text given", () => {
    expect(textCut({ chars: 92000, text: "x".repeat(200) })).toBe(true);
    expect(textCut({ chars: 200, text: "x".repeat(200) })).toBe(false);
    expect(textCut({ chars: 200 })).toBe(false);
  });
});
