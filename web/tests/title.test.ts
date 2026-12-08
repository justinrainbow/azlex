import { describe, expect, it } from "vitest";
import { pageTitle } from "../src/title.ts";

describe("pageTitle", () => {
  it("names the tab after the page's heading", () => {
    expect(pageTitle("§ 13-4517\nIncompetent defendants")).toBe("§ 13-4517 Incompetent defendants | azlex");
    expect(pageTitle("  ")).toBe("azlex");
    expect(pageTitle(null)).toBe("azlex");
  });
});

describe("pageTitle with a chosen tab", () => {
  it("names the tab after the page, and leaves a page without one alone", () => {
    expect(pageTitle("56th Legislature, 2nd Regular Session (2024)", "Floor votes")).toBe(
      "56th Legislature, 2nd Regular Session (2024): Floor votes | azlex",
    );
    expect(pageTitle("Sessions", null)).toBe("Sessions | azlex");
    expect(pageTitle("", "Members")).toBe("azlex");
    expect(pageTitle("Search “water”", "All")).toBe("Search “water” | azlex");
  });
});
