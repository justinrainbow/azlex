import { describe, expect, it } from "vitest";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { lawText, partStarts, reflowed, summaryText } from "../src/components/Text.tsx";

const links = (t: string) =>
  lawText(t)
    .filter((e): e is ReactElement<{ to: string; children: ReactNode }> => isValidElement(e))
    .map((e) => [e.props.to, e.props.children]);

describe("lawText", () => {
  it("links each section a statute cites, alone or in a list", () => {
    expect(links("pursuant to section 13-4521 or title 36")).toEqual([
      ["/ars/13-4521", "13-4521"],
      ["/titles/36", "title 36"],
    ]);
    expect(links("sections 13-4501, 13-4517 and 36-2903.01 apply")).toEqual([
      ["/ars/13-4501", "13-4501"],
      ["/ars/13-4517", "13-4517"],
      ["/ars/36-2903.01", "36-2903.01"],
    ]);
    expect(links("§ 9-462.04")).toEqual([["/ars/9-462.04", "9-462.04"]]);
  });

  it("links a title's chapter to that chapter in the title's contents", () => {
    expect(links("pursuant to title 36, chapter 5.")).toEqual([["/titles/36#chapter-5", "title 36, chapter 5"]]);
  });

  it("leaves a federal title unlinked", () => {
    expect(links("title 42, United States Code, section 1396")).toEqual([]);
    expect(links("title 26 of the United States Code")).toEqual([]);
    expect(links("42 U.S.C. and title 36, chapter 29")).toEqual([["/titles/36#chapter-29", "title 36, chapter 29"]]);
    expect(links("title 37, chapter 1, section 101, United States Code")).toEqual([]);
    expect(links("title 10 or 32, United States Code.")).toEqual([]);
  });

  it("links a decimal chapter whole", () => {
    expect(links("title 36, chapter 17.1, article 2")).toEqual([["/titles/36#chapter-17.1", "title 36, chapter 17.1"]]);
  });

  it("keeps the text around the links, and leaves a bare number or a year range alone", () => {
    expect(lawText("subsection A, paragraph 4 of this section, fiscal year 2019-2020").join("")).toBe(
      "subsection A, paragraph 4 of this section, fiscal year 2019-2020",
    );
    const parts = lawText("see section 13-4521.");
    expect(parts.filter((x) => typeof x === "string").join("|")).toBe("see |section |.");
  });
});

describe("summaryText", () => {
  it("drops the staff page's own pointers", () => {
    expect(summaryText("Appropriates monies for FY 2024. Click here for the Governor's veto letter.")).toBe(
      "Appropriates monies for FY 2024.",
    );
  });
});

describe("reflowed", () => {
  it("rejoins a sentence broken by the page's width, and keeps a break before a capital", () => {
    expect(reflowed("along with the twelve other bills that were\ntransmitted to my office.\nFive weeks ago")).toBe(
      "along with the twelve other bills that were transmitted to my office.\nFive weeks ago",
    );
    expect(reflowed("Five weeks ago, | stood before the legislature. | spoke about it; I'm sure")).toBe(
      "Five weeks ago, I stood before the legislature. I spoke about it; I'm sure",
    );
    expect(reflowed("before we begin, 1 would like to honor; 1 bill passed")).toBe(
      "before we begin, I would like to honor; 1 bill passed",
    );
  });
});

describe("partStarts", () => {
  const OCR = /(~~[\s\S]+?~~|\+\+[\s\S]+?\+\+|<!--\s*[\s\S]*?\s*-->)/g;
  const spans = (t: string) => [...t.matchAll(OCR)].map((m) => m[0]);
  it("cuts at the size, or past it where a span is open, and nowhere inside a span", () => {
    const text = `${"a".repeat(8)}++added across++${"b".repeat(8)}~~struck~~${"c".repeat(20)}`;
    const starts = partStarts(text, 10);
    expect(starts[0]).toBe(0);
    // 10 falls inside "++added across++" (8 to 24): the first part runs to its end
    expect(starts[1]).toBe(24);
    const parts = starts.map((s, i) => text.slice(s, starts[i + 1] ?? text.length));
    expect(parts.join("")).toBe(text);
    expect(parts.flatMap(spans)).toEqual(spans(text));
  });
  it("depends on the text alone: the same cuts every time, one part for a short text", () => {
    const text = `x ++y++ `.repeat(5000);
    expect(partStarts(text, 1000)).toEqual(partStarts(text, 1000));
    expect(partStarts("short", 1000)).toEqual([0]);
    // a size of 0 or less is one part, not a loop
    expect(partStarts("anything at all", 0)).toEqual([0]);
  });
  it("moves a cut on to the next space, outside every span, so no word is split", () => {
    const text = `${"word ".repeat(30)}tail`;
    const starts = partStarts(text, 12);
    for (const at of starts.slice(1)) expect(/\s/.test(text[at])).toBe(true);
  });
});
