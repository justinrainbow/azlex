import { describe, expect, it } from "vitest";
import { tabStep } from "../src/components/Tabs.tsx";

describe("tab keys", () => {
  it("moves with the arrows, wrapping at the ends, and jumps with Home and End", () => {
    expect(tabStep("ArrowRight", 0, 3)).toBe(1);
    expect(tabStep("ArrowRight", 2, 3)).toBe(0);
    expect(tabStep("ArrowLeft", 0, 3)).toBe(2);
    expect(tabStep("Home", 2, 3)).toBe(0);
    expect(tabStep("End", 0, 3)).toBe(2);
    expect(tabStep("Enter", 1, 3)).toBeNull();
  });

  it("a column of tabs moves with the up and down arrows instead", () => {
    expect(tabStep("ArrowDown", 0, 3, true)).toBe(1);
    expect(tabStep("ArrowUp", 0, 3, true)).toBe(2);
    expect(tabStep("ArrowRight", 0, 3, true)).toBeNull();
    expect(tabStep("End", 0, 3, true)).toBe(2);
  });
});
