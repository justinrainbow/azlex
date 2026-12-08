import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WebLink } from "../src/components/WebLink.tsx";

const html = (href: string | null) =>
  renderToStaticMarkup(createElement(WebLink, { href } as Parameters<typeof WebLink>[0], "the source"));

describe("WebLink", () => {
  it("links a web address in a new tab, and shows anything else as plain text", () => {
    expect(html("https://www.azleg.gov/x.pdf")).toBe(
      '<a href="https://www.azleg.gov/x.pdf" target="_blank" rel="noreferrer">the source</a>',
    );
    expect(html("javascript:alert(1)")).toBe("<span>the source</span>");
    expect(html(null)).toBe("<span>the source</span>");
  });
});
