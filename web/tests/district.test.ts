import { describe, expect, it } from "vitest";
import {
  countyWords,
  deviationWords,
  districtHref,
  electionYear,
  leanWords,
  legislatureOf,
  mapOf,
  onCurrentMap,
  project,
  recounted,
  sittingYear,
} from "../src/components/District.tsx";

describe("districts", () => {
  it("names the counties, the most people first, without shares", () => {
    expect(countyWords({ Maricopa: 238391 })).toBe("Maricopa");
    expect(countyWords({ Pinal: 39, Pima: 61 })).toBe("Pima and Pinal");
    expect(countyWords({ Gila: 2000, Yavapai: 236000, Coconino: 900 })).toBe("Yavapai, Gila and Coconino");
  });

  it("gives competitiveness as the larger side's lead", () => {
    expect(leanWords({ competitiveness_dem_pct: 49.22, competitiveness_rep_pct: 50.78 })).toBe("R+1.6");
    expect(leanWords({ competitiveness_dem_pct: 67.4, competitiveness_rep_pct: 32.6 })).toBe("D+34.8");
    expect(leanWords({})).toBeNull();
  });

  it("says how far the population is from the ideal", () => {
    expect(deviationWords({ deviation: -12909, deviation_pct: -5.42 })).toBe("12,909 under (5.42%)");
    expect(deviationWords({ deviation: 517, deviation_pct: 0.22 })).toBe("517 over (0.22%)");
  });

  it("links a district only from the 56th Legislature on", () => {
    expect(legislatureOf("56th-legislature-1st-regular-session")).toBe(56);
    expect(onCurrentMap(legislatureOf("55th-legislature-2nd-regular-session"))).toBe(false);
    expect(onCurrentMap(57)).toBe(true);
  });

  it("finds the map a legislature was elected on, and links to it", () => {
    expect(mapOf(57)?.name).toBe("the 2022–2030 map");
    expect(mapOf(55)?.name).toBe("the 2012–2020 map");
    expect(mapOf(51)?.name).toBe("the 2012–2020 map");
    expect(mapOf(50)?.name).toBe("the 2004–2010 map");
    expect(mapOf(47)?.name).toBe("the 2004–2010 map");
    expect(mapOf(46)).toBeNull();
    expect([electionYear(50), sittingYear(50)]).toEqual([2010, 2011]);
    expect([electionYear(56), sittingYear(56)]).toEqual([2022, 2023]);
    expect(districtHref(4, "legislative", 50)).toBe("/districts/legislative/4?legislature=50");
    expect(districtHref(4, "legislative", 57)).toBe("/districts/legislative/4");
    expect(districtHref(4)).toBe("/districts/legislative/4");
  });

  it("draws an outline north up, its longer side 1000 units", () => {
    const { d, width, height } = project({
      type: "Polygon",
      coordinates: [
        [
          [-112, 33],
          [-111, 33],
          [-111, 34],
          [-112, 33],
        ],
      ],
    });
    expect(Math.max(width, height)).toBeCloseTo(1000);
    expect(height).toBe(1000); // a degree of latitude is longer than one of longitude at 33°
    expect(d.startsWith("M0.0,1000.0")).toBe(true);
  });

  it("finds the past races under the group named for the map's first year", () => {
    const f = { deviation: 1, recounted_on_2022_lines: { pres_2020_dem_pct: 51.55 } };
    expect(recounted(f)).toEqual({ year: 2022, races: { pres_2020_dem_pct: 51.55 } });
    expect(recounted({ deviation: 1 })).toEqual({ year: null, races: {} });
  });
});
