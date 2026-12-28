// A rejected measure's note drops the uncertain-date note only on the act's own page: on a section's history the
// uncertain note is about other acts' events and stays (builds from 2026-12-10).
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Caveats, caveatLead, ownActCaveats } from "../src/components/Envelope.tsx";
import { actLabel } from "../src/components/Text.tsx";

const rejected = {
  code: "referendum_rejected",
  text: "Proposition 202 was rejected by the voters at the 2000 General election: its changes never took effect.",
};
const uncertain = {
  code: "effective_uncertain",
  text: "Some events have no firm effective date; their clause text is included.",
};

describe("rejected measures and uncertain dates", () => {
  it("a section's history keeps both notes", () => {
    const html = renderToStaticMarkup(createElement(Caveats, { caveats: [uncertain, rejected] }));
    expect(html).toContain("Rejected by the voters");
    expect(html).toContain("Effective date uncertain");
  });
  it("an act's own page drops the uncertain date beside the rejection", () => {
    expect(ownActCaveats([uncertain, rejected])).toEqual([rejected]);
  });
  it("an act not rejected keeps its uncertain date", () => {
    expect(ownActCaveats([uncertain])).toEqual([uncertain]);
    expect(ownActCaveats(undefined)).toBeUndefined();
  });
  it("shows a note served once per event only once", () => {
    const late = {
      code: "amended_late",
      text: "Laws 1996, ch. 76, sec. 306 moved this act's day from January 1, 1997 to October 1, 1997.",
    };
    const html = renderToStaticMarkup(createElement(Caveats, { caveats: [late, uncertain, late] }));
    expect(html.split("from January 1, 1997").length - 1).toBe(1);
  });
  it("leads a note that names no act with the act it carries", () => {
    const part = {
      code: "retroactive_in_part",
      text: "The retroactive day reaches only the part of 42-1310.01 the clause names (subsection A, paragraph 42).",
      act: { year: 1998, chapter: "286", act_section: "4" },
    };
    expect(caveatLead(part)).toBe("Laws 1998, ch. 286, § 4: ");
    expect(caveatLead({ code: "amended_late", text: "…", act: { year: 1995, chapter: "132" } })).toBe(
      "Laws 1995, ch. 132: ",
    );
    expect(
      caveatLead({
        code: "retroactive_in_part",
        text: "…",
        act: { year: 1990, chapter: "9", session_slug: "39th-legislature-3rd-special-session", act_section: "20" },
      }),
    ).toBe("Laws 1990, 3rd Special Session, ch. 9, § 20: ");
    expect(
      caveatLead({
        code: "amended_late",
        text: "…",
        act: { year: 1912, chapter: "5", session_slug: "1st-legislature-special-session" },
      }),
    ).toBe("Laws 1912, Special Session, ch. 5: ");
    expect(caveatLead({ code: "ocr_text", text: "…", act: { year: 1995, chapter: "132" } })).toBe("");
    expect(caveatLead({ code: "amended_late", text: "…" })).toBe("");
    expect(renderToStaticMarkup(createElement(Caveats, { caveats: [part] }))).toContain(
      "Laws 1998, ch. 286, § 4: The retroactive day",
    );
  });
});

describe("actLabel names a special session", () => {
  it("adds the session to a special session's act", () => {
    expect(
      actLabel({
        year: 1980,
        chapter: "8",
        bill: "SB1001",
        act_section: "1",
        session_slug: "34th-legislature-2nd-special-session",
      }),
    ).toBe("Laws 1980, 2nd Special Session, ch. 8 (SB 1001), § 1");
    expect(actLabel({ year: 1912, chapter: "5", session_slug: "1st-legislature-special-session" })).toBe(
      "Laws 1912, Special Session, ch. 5",
    );
    expect(actLabel({ year: 1980, chapter: "8", session_slug: "1980-34th-2r" })).toBe("Laws 1980, ch. 8");
  });
});

describe("a note quoting an amending act's marks", () => {
  it("shows struck and added text, not the marks (45-615.01)", () => {
    const html = renderToStaticMarkup(
      createElement(Caveats, {
        caveats: [
          {
            code: "date_settled",
            text: 'Laws 2026, ch. 131, sec. 4 amends sec. 8: "is repealed from and after March 31, ~~2028~~ 2033."',
          },
        ],
      }),
    );
    expect(html).not.toContain("~~");
    expect(html).toMatch(/<del><span class="sr-only">struck: <\/span>2028<\/del> 2033/);
  });
});
