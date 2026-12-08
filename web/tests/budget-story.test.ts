import { describe, expect, it } from "vitest";
import {
  theName,
  became,
  becameFinding,
  changeBars,
  changeFinding,
  goesBars,
  goesFinding,
  yearsFinding,
  type StoryRow,
} from "../src/components/BudgetStory.tsx";
import { isGeneralFund, type Line } from "../src/components/Appropriations.tsx";

const figures = (general: number, extra: Partial<Line["figures"]> = {}): Line["figures"] => ({
  carry_in: 0,
  general,
  capital: 0,
  supplemental: 0,
  net: general,
  expended: general,
  lapsed: 0,
  carry_out: 0,
  ...extra,
});
const line = (agency: string, statement: string, general: number, extra: Partial<Line["figures"]> = {}): Line => ({
  fiscal_year: 2025,
  statement,
  function: null,
  agency,
  agency_key: agency.slice(0, 3),
  agency_code: null,
  code: null,
  name: "Operating lump sum",
  figures: figures(general, extra),
  checked: true,
  page: null,
  source_url: null,
  acts: [],
});
const row = (agency: string, lines: Line[], change: number | null = null, before: number | null = null): StoryRow => ({
  agency,
  lines,
  approp: lines.reduce((t, l) => t + (l.figures.general ?? 0), 0),
  change,
  before,
  countedWith: null,
});

describe("where the money goes", () => {
  const rows = [
    row("AHCCCS", [line("AHCCCS", "General Fund", 2e9), line("AHCCCS", "Other Appropriated Funds", 3e9)]),
    row("DEPARTMENT OF EDUCATION", [line("DEPARTMENT OF EDUCATION", "General Fund", 4e9)]),
    row("STATE TREASURER", [line("STATE TREASURER", "General Fund", 1e8)]),
    row("BOARD OF BARBERS", [line("BOARD OF BARBERS", "Other Appropriated Funds", 1e6)]),
  ];
  it("ranks the agencies by what was appropriated with supplementals and folds the rest into one bar", () => {
    const bars = goesBars(rows, "all", 2);
    expect(bars.map((b) => b.name)).toEqual(["AHCCCS", "Department of Education", "All other 2 agencies"]);
    expect(bars[0]).toMatchObject({ total: 5e9, gf: 2e9 });
    expect(bars[2]).toMatchObject({ total: 1.01e8, gf: 1e8, others: 2 });
  });
  it("says who takes the money", () => {
    expect(goesFinding(2025, goesBars(rows, "all"), "all", "")).toBe(
      "AHCCCS alone takes 55% of fiscal 2025's $9.1 billion.",
    );
    const spread = [
      row("A", [line("A", "General Fund", 3e9)]),
      row("B", [line("B", "General Fund", 2.5e9)]),
      row("C", [line("C", "General Fund", 2e9)]),
      row("D", [line("D", "General Fund", 1e9)]),
    ];
    expect(goesFinding(2025, goesBars(spread, "all"), "all", "")).toBe(
      "A, B and C take 88% of fiscal 2025's $8.5 billion.",
    );
    expect(goesFinding(2025, goesBars(rows.slice(1), "all"), "all", "")).toBe(
      "The Department of Education alone takes 98% of fiscal 2025's $4.1 billion.",
    );
    // the General Fund alone: the page hands the story the fund's lines only
    const gf = rows.map((r) => ({ ...r, lines: r.lines.filter(isGeneralFund) })).filter((r) => r.lines.length);
    expect(goesFinding(2025, goesBars(gf, "general"), "general", "")).toBe(
      "The Department of Education alone takes 66% of fiscal 2025's $6.1 billion from the General Fund.",
    );
    expect(goesFinding(2025, goesBars(rows.slice(2, 3), "all"), "all", "treasurer")).toBe(
      "The State Treasurer takes all of the $100.0 million on the lines that match “treasurer”.",
    );
    expect(goesFinding(2025, [], "all", "")).toMatch(/^Nothing was appropriated/);
  });
});

describe("what became of it", () => {
  it("splits what was available into expended, carried forward and reverted", () => {
    const lines = [
      line("A", "General Fund", 100, { net: 120, expended: 90, carry_out: 10, lapsed: 20 }),
      line("B", "General Fund", 50, { net: 60, expended: 60, carry_out: 0, lapsed: 0 }),
    ];
    const b = became(lines);
    expect(b).toEqual({ net: 180, spent: 150, carried: 10, reverted: 20 });
    expect(becameFinding(2025, b)).toBe(
      "Of the $180 available in fiscal 2025, 83% was expended, 6% carried forward and 11% reverted.",
    );
    expect(becameFinding(2025, { net: 0, spent: 0, carried: 0, reverted: 0 })).toMatch(
      /^The report gives no money available/,
    );
    expect(becameFinding(2010, { net: 8e9, spent: 7.9e9, carried: 3.5e7, reverted: 1.156e8 })).toBe(
      "Of the $8.0 billion available in fiscal 2010, 99% was expended, under 1% carried forward and 1% reverted.",
    );
  });
});

describe("who gained and who lost", () => {
  const rows = [
    row("AHCCCS", [line("AHCCCS", "General Fund", 5e9)], 1.2e9, 3.8e9),
    row("DEPARTMENT OF EDUCATION", [line("DEPARTMENT OF EDUCATION", "General Fund", 4e9)], 2e8, 3.8e9),
    row("DEPARTMENT OF ECONOMIC SECURITY", [line("DEPARTMENT OF ECONOMIC SECURITY", "General Fund", 1e9)], -3e8, 1.3e9),
    row("STATE TREASURER", [line("STATE TREASURER", "General Fund", 1e8)], -1e7, 1.1e8),
    row("NEW BOARD", [line("NEW BOARD", "General Fund", 1e6)], null, null),
    {
      ...row("CORRECTIONAL EDUCATION", [line("CORRECTIONAL EDUCATION", "General Fund", 1e6)], -1e9, 1e9),
      countedWith: "DOC",
    },
  ];
  it("takes the largest increases, then the cuts with the deepest last, skipping rows without a change", () => {
    expect(changeBars(rows, 1).map((b) => b.name)).toEqual(["AHCCCS", "Department of Economic Security"]);
    expect(changeBars(rows).map((b) => b.change)).toEqual([1.2e9, 2e8, -1e7, -3e8]);
  });
  it("names the largest increase and the largest cut", () => {
    expect(changeFinding(2025, changeBars(rows))).toBe(
      "From fiscal 2024, the largest increase went to AHCCCS, up $1.2 billion; the largest cut to the Department of Economic Security, down $300.0 million.",
    );
    expect(changeFinding(2025, changeBars(rows.slice(0, 2)))).toBe(
      "From fiscal 2024, the largest increase went to AHCCCS, up $1.2 billion; no agency was cut.",
    );
    expect(changeFinding(2025, [])).toBe("No agency's appropriation moved against fiscal 2024's report.");
  });
});

const yr = (fiscal_year: number, general: number) => ({
  fiscal_year,
  afr: { general, capital: 0, supplemental: 0, net: general, expended: general },
});

describe("the run of years", () => {
  it("tells the first and last year, and the chosen one where it is neither", () => {
    const years = [yr(2002, 12e9), yr(2010, 9.8e9), yr(2025, 45.3e9)];
    expect(yearsFinding(years, 2025)).toBe(
      "Appropriations, with supplementals, rose from $12.0 billion in fiscal 2002 to $45.3 billion in fiscal 2025.",
    );
    expect(yearsFinding(years, 2010)).toBe(
      "Appropriations, with supplementals, rose from $12.0 billion in fiscal 2002 to $45.3 billion in fiscal 2025; fiscal 2010's were $9.8 billion.",
    );
    expect(yearsFinding([yr(2002, 12e9), yr(2010, 20e9), yr(2025, 14e9)], 2025)).toBe(
      "Appropriations, with supplementals, rose from $12.0 billion in fiscal 2002 to $14.0 billion in fiscal 2025, peaking at $20.0 billion in fiscal 2010.",
    );
    expect(yearsFinding([yr(2002, 10e9), yr(2003, 10.1e9)], 2003)).toBe(
      "Appropriations, with supplementals, held at about $10.1 billion from fiscal 2002 to fiscal 2003.",
    );
  });
});

describe("an agency's name in a sentence", () => {
  it("gives a department or board its article and leaves a proper name or acronym alone", () => {
    expect(theName("Department of Transportation")).toBe("the Department of Transportation");
    expect(theName("Arizona Board of Regents")).toBe("the Arizona Board of Regents");
    expect(theName("State Treasurer")).toBe("the State Treasurer");
    expect(theName("Arizona State University")).toBe("Arizona State University");
    expect(theName("AHCCCS")).toBe("AHCCCS");
    expect(theName("Northern Arizona University")).toBe("Northern Arizona University");
  });
});
