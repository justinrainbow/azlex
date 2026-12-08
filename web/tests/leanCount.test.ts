import { describe, expect, it } from "vitest";
import { leanCountWords } from "../src/routes/Districts.tsx";
import type { District } from "../src/components/District.tsx";

const district = (n: number, dem: number | null, rep: number | null): District => ({
  kind: "legislative",
  district: n,
  name: `District ${n}`,
  population: 1,
  counties: {},
  figures: { recounted_on_2022_lines: { competitiveness_dem_pct: dem, competitiveness_rep_pct: rep } },
});

describe("the districts' lean count", () => {
  it("counts the districts each party leads on the commission's figures, and the even ones", () => {
    expect(leanCountWords([district(1, 40, 60), district(2, 55, 45), district(3, 50, 50)], "legislative")).toBe(
      "On the commission's figures, 1 of the 3 legislative districts lean Republican and 1 Democratic; 1 is even.",
    );
  });

  it("says nothing where no district carries the figures", () => {
    expect(leanCountWords([district(4, null, null)], "legislative")).toBeNull();
  });
});
