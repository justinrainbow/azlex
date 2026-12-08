import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Marked } from "../src/components/Text.tsx";
import { depth, quiet } from "../src/components/Text.tsx";

/** The depths of a run of labels, each read after the one before it. */
function depths(labels: string[]) {
  let prev: { level: number; label: string } | null = null;
  return labels.map((label) => {
    const level = depth(label, prev);
    prev = { level, label };
    return level;
  });
}

describe("subsection label depth", () => {
  it("reads A., 1., (a) and (i) as four levels", () => {
    expect(depths(["A.", "1.", "(a)", "(i)", "(ii)", "(b)", "2.", "B."])).toEqual([0, 1, 2, 3, 3, 2, 1, 0]);
  });

  it("keeps (i), (v) and (x) as letters inside a run of letters", () => {
    expect(depths(["(g)", "(h)", "(i)", "(j)"])).toEqual([2, 2, 2, 2]);
    expect(depths(["(u)", "(v)", "(w)"])).toEqual([2, 2, 2]);
  });

  it("continues a roman run through (iv), (v) and (ix), (x)", () => {
    expect(depths(["(a)", "(i)", "(ii)", "(iii)", "(iv)", "(v)", "(vi)"])).toEqual([2, 3, 3, 3, 3, 3, 3]);
  });
});

describe("quiet", () => {
  it("title-cases a shouted title, keeping its small words down", () => {
    expect(quiet("STATE OF THE STATE ADDRESS")).toBe("State of the State Address");
    expect(quiet("MESSAGE OF THE GOVERNOR")).toBe("Message of the Governor");
    expect(quiet("KATIE HOBBS")).toBe("Katie Hobbs");
    expect(quiet("ERNEST W. McFARLAND")).toBe("Ernest W. McFarland");
    expect(quiet("GEO. W. P. HUNT")).toBe("Geo. W. P. Hunt");
  });
  it("starts a new part after a semicolon, colon or bracket", () => {
    expect(quiet("DAY OF RACIAL HEALING; OBSERVED")).toBe("Day of Racial Healing; Observed");
    expect(quiet("WATER: THE COLORADO RIVER (AN ACT)")).toBe("Water: The Colorado River (An Act)");
    expect(quiet("")).toBe("");
    expect(quiet(null)).toBe("");
  });
});

describe("Marked", () => {
  it("marks each filter word in a heading, case apart, and leaves a heading with none alone", () => {
    expect(renderToStaticMarkup(Marked({ text: "Medical marijuana; definitions", words: ["marijuana"] }))).toBe(
      "Medical <mark>marijuana</mark>; definitions",
    );
    expect(renderToStaticMarkup(Marked({ text: "Marijuana dispensaries", words: ["marijuana", "disp"] }))).toBe(
      "<mark>Marijuana</mark> <mark>disp</mark>ensaries",
    );
    expect(renderToStaticMarkup(Marked({ text: "Definitions", words: [] }))).toBe("Definitions");
    expect(renderToStaticMarkup(Marked({ text: "Fees (a)", words: ["(a)"] }))).toBe("Fees <mark>(a)</mark>");
  });
});

describe("governor's messages from Arizona Memory's own items", () => {
  it("marks an item's page as a page, as it marks a volume's", async () => {
    const { OcrText } = await import("../src/components/Text.tsx");
    const text = "<!-- 129755 p2 -->To the First Legislature <!-- sl-1912/p0012 -->";
    const html = renderToStaticMarkup(createElement(OcrText, { text }));
    expect(html).toContain(">page 2<");
    expect(html).toContain(">page 12<");
  });

  it("keeps a printed title, and names a heading cut to its first line plainly", async () => {
    const { messageTitle } = await import("../src/components/Text.tsx");
    expect(messageTitle("STATE OF THE STATE ADDRESS")).toBe("State of the State Address");
    expect(messageTitle("MESSAGE")).toBe("Governor's message");
    expect(messageTitle("GOVERNOR'S MESSAGE TO THE")).toBe("Governor's message");
    expect(messageTitle(null)).toBe("Governor's message");
  });
});

describe("the Arizona Memory message's caveat", () => {
  it("says the pages are marked without the marker's syntax", async () => {
    const { readerText } = await import("../src/caveats.ts");
    const t = readerText(
      "ocr_text",
      "The message is OCR of the Arizona Memory Project's scan of it as an item of its own (1912 SOTS Msg to the First Leg (https://azmemory.azlibrary.gov/nodes/view/129755)), not of the Session Laws; quote it sparingly and check figures against the page (each page is marked <!-- item pN -->).",
    );
    expect(t).not.toContain("<!--");
    expect(t).not.toContain("https://");
    expect(t).toContain("an item of its own, cited under the text, not of the Session Laws");
    expect(t).toMatch(/each page's start is marked in the text\.$/);
  });
});

describe("a message read from an Arizona Memory item and then the Session Laws", () => {
  it("drops the item's address and both marker syntaxes from its caveat", async () => {
    const { readerText } = await import("../src/caveats.ts");
    const t = readerText(
      "ocr_text",
      "The message is read from the Arizona Memory Project's copy of it as an item of its own (1964 SOTS Msg to the Twenty-sixth Leg (https://azmemory.azlibrary.gov/nodes/view/129813)), OCR where that is a scan, followed by the session's other messages as the printed Session Laws give them (OCR); quote it sparingly and check figures against the page (each page is marked <!-- item pN --> or <!-- volume/pNNNN -->).",
    );
    expect(t).not.toContain("<!--");
    expect(t).not.toContain("https://");
    expect(t).toContain("an item of its own, cited under the text, OCR where that is a scan");
    expect(t).toMatch(/each page's start is marked in the text\.$/);
  });
});
