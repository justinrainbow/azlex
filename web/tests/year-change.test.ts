import { describe, expect, it } from "vitest";
import { type ActLink, type Line } from "../src/components/Appropriations.tsx";
import {
  changeWords,
  compareLines,
  delta,
  lineKey,
  pctWords,
  signedDollars,
  supNote,
  pctShort,
} from "../src/components/YearChange.tsx";

const line = (
  name: string,
  general: number,
  statement = "GENERAL FUND",
  acts: Partial<ActLink>[] = [],
  supplemental = 0,
) =>
  ({
    name,
    statement,
    division: null,
    agency: "AHCCCS",
    figures: { general, capital: 0, supplemental },
    acts: acts as ActLink[],
  }) as Line;
const funded = (name: string, general: number, fund: string) => ({ ...line(name, general, "OTHER FUNDS"), fund });

describe("lines matched by fund", () => {
  it("tells two funds' lines of one name apart where both years number their funds", () => {
    const rows = compareLines(
      [
        funded("OPERATING LUMP SUM", 100, "1107 PERSONNEL DIVISION FUND"),
        funded("OPERATING LUMP SUM", 50, "4231 TELECOMMUNICATIONS FUND"),
      ],
      [
        funded("OPERATING LUMP SUM", 80, "1107 PERSONNEL DIVISION FUND"),
        funded("OPERATING LUMP SUM", 70, "4231 TELECOMMUNICATIONS FUND"),
      ],
    );
    expect(rows.map((r) => [r.group, r.before, r.now])).toEqual([
      ["Other Funds: Personnel Division Fund (fund 1107)", 80, 100],
      ["Other Funds: Telecommunications Fund (fund 4231)", 70, 50],
    ]);
  });
  it("matches without the fund against a year whose report numbers none", () => {
    const rows = compareLines(
      [
        funded("OPERATING LUMP SUM", 100, "1107 PERSONNEL DIVISION FUND"),
        funded("OPERATING LUMP SUM", 50, "4231 TELECOMMUNICATIONS FUND"),
      ],
      [line("OPERATING LUMP SUM", 80, "OTHER FUNDS"), line("OPERATING LUMP SUM", 70, "OTHER FUNDS")],
    );
    expect(rows.map((r) => [r.group, r.before, r.now])).toEqual([["Other Funds", 150, 150]]);
  });
});

describe("an agency's lines against the year before", () => {
  const before = [
    line("TRADITIONAL MEDICAID SERVICES", 1000),
    line("PROPOSITION 204 SERVICES", 300),
    line("PROPOSITION 204 SERVICES", 200),
    line("OLD PROGRAM", 50),
    line("PROPOSITION 204 SERVICES", 900, "OTHER FUNDS"),
  ];
  const act = { year: 2024, chapter: "209", unit: "19", confidence: "high", basis: null };
  const now = [
    line("Traditional Medicaid  Services", 1200, "GENERAL FUND", [act]),
    line("PROPOSITION 204 SERVICES", 600),
    line("NEW PROGRAM", 10),
    line("PROPOSITION 204 SERVICES", 900, "OTHER FUNDS"),
  ];
  const rows = compareLines(now, before);

  it("matches lines by fund and name, case and spacing aside, and adds a name's lines together", () => {
    expect(lineKey(line("Traditional  Medicaid Services", 1))).toBe(lineKey(line("TRADITIONAL MEDICAID SERVICES", 1)));
    const gf204 = rows.find((r) => r.name === "Proposition 204 Services" && r.group === "General Fund")!;
    expect(gf204.before).toBe(500);
    expect(gf204.now).toBe(600);
    const other = rows.find((r) => r.group === "Other Funds")!;
    expect([other.before, other.now]).toEqual([900, 900]);
  });
  it("marks a line only one report has, and keeps the newer year's acts", () => {
    expect(rows.find((r) => r.name === "New Program")).toMatchObject({ before: null, now: 10 });
    expect(rows.find((r) => r.name === "Old Program")).toMatchObject({ before: 50, now: null });
    expect(rows.find((r) => r.name === "Traditional Medicaid Services")!.acts).toEqual([act]);
  });
  it("puts the largest change first", () => {
    expect(rows.map((r) => delta(r))).toEqual([200, 100, -50, 10, 0]);
  });
  it("says a change as a share of the year before", () => {
    expect(pctWords(rows[0])).toBe("up 20%");
    expect(pctWords(rows[1])).toBe("up 20%");
    expect(pctWords(rows.find((r) => r.name === "Old Program")!)).toBe("not in this year's report");
    expect(pctWords(rows.find((r) => r.name === "New Program")!)).toBe("new this year");
    expect(pctWords(rows.find((r) => r.group === "Other Funds")!)).toBe("unchanged");
    expect(pctWords({ key: "", name: "", group: "", before: 1000, now: 996, beforeSup: 0, nowSup: 0, acts: [] })).toBe(
      "down 0.4%",
    );
    expect(
      pctWords({ key: "", name: "", group: "", before: 1_000_000, now: 1_000_100, beforeSup: 0, nowSup: 0, acts: [] }),
    ).toBe("up less than 0.1%");
  });
  it("writes a change with its sign before the dollars", () => {
    expect(signedDollars(1234)).toBe("+$1,234");
    expect(signedDollars(-50)).toBe("−$50");
    expect(signedDollars(0)).toBe("$0");
  });
  it("keeps supplementals in the figure compared, and says them under it", () => {
    const [r] = compareLines([line("A", 100, "GENERAL FUND", [], 25)], [line("A", 100, "GENERAL FUND", [], -10)]);
    expect([r.before, r.now, r.beforeSup, r.nowSup]).toEqual([90, 125, -10, 25]);
    expect(pctWords(r)).toBe("up 39%");
    expect(supNote(25)).toBe("with $25 in supplementals");
    expect(supNote(-10)).toBe("less $10 in reductions");
    expect(supNote(0)).toBeNull();
  });
  it("says the change in a sentence", () => {
    expect(changeWords("AHCCCS", 2025, rows)).toBe(
      "From fiscal 2024 to fiscal 2025, AHCCCS's appropriation, with supplementals, rose $260 (up 11%), from $2,450 to $2,710. 3 lines are in both years' reports (matched by fund and name, a name's lines added together), 1 is new in fiscal 2025 and 1 of fiscal 2024's is not in it.",
    );
    expect(changeWords("X", 2010, compareLines([line("A", 5)], [line("B", 5)]))).toContain(
      "was unchanged at $5. 0 lines are in both years' reports",
    );
    expect(changeWords("X", 2010, compareLines([line("A", 5)], [line("B", 5)]))).toContain(
      "name their lines differently",
    );
  });
  it("gives the percent alone for a narrow cell", () => {
    expect(pctShort(100, 8)).toBe("92%");
    expect(pctShort(100, 104.8)).toBe("4.8%");
    expect(pctShort(100, 100)).toBe("");
    expect(pctShort(0, 50)).toBe("");
  });
});
