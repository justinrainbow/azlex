import { describe, expect, it } from "vitest";
import { readerText } from "../src/caveats.ts";
import { agencyVitals, noExpenditureWords } from "../src/routes/AgencyMoney.tsx";
import { checksNote } from "../src/components/Appropriations.tsx";

const line = (name: string, net: number, expended: number, fund = "") => ({
  name,
  fund,
  figures: { net, expended, lapsed: net - expended, carry_out: 0 },
});

describe("lines the report lapses whole", () => {
  it("names them in a sentence for the newest report, with the universities' convention where it applies", () => {
    const lines = [
      line(
        "OPERATING LUMP SUM APPROPRIATION - MAIN",
        330_871_200,
        0,
        "1402 U OF A MAIN CAMPUS COLLECTIONS - APPROPRIATIONS FUND",
      ),
      line("AGRICULTURE", 12_283_900, 0, "1402 U OF A MAIN CAMPUS COLLECTIONS - APPROPRIATIONS FUND"),
      line("AGRICULTURE", 28_397_500, 28_397_500),
    ];
    expect(noExpenditureWords(lines, 2025)).toBe(
      "In the fiscal 2025 report, 2 lines print no expenditure and lapse the whole appropriation (Operating Lump Sum Appropriation - Main and Agriculture): the report records none against them, which is not to say nothing was spent. The universities' tuition and fee collections funds are printed this way in every report from fiscal 2019, so their expended totals fall from fiscal 2018.",
    );
  });
  it("says one line in the singular, lists at most three names, and is silent where every line spent", () => {
    expect(noExpenditureWords([line("REIMBURSABLE PROGRAMS", 50_000, 0)], 2019)).toBe(
      "In the fiscal 2019 report, one line prints no expenditure and lapses the whole appropriation (Reimbursable Programs): the report records none against it, which is not to say nothing was spent.",
    );
    const five = ["A", "B", "C", "D", "E"].map((n) => line(n, 10, 0));
    expect(noExpenditureWords(five, 2020)).toContain("(A, B and 3 more)");
    expect(noExpenditureWords([line("X", 10, 10), line("Y", 0, 0)], 2020)).toBeNull();
  });
  it("rewords the tool's caveat without the fiscal-year codes", () => {
    const uni =
      "6 lines print no expenditure and lapse their whole net appropriation: the report records none against the line, which is not to say nothing was spent. From FY2019 the universities' collections funds (U of A, ASU, NAU) are printed this way every year, so their expended totals drop from FY2018.";
    expect(readerText("no_expenditure_printed", uni)).toBe(
      "6 lines of the report print no expenditure and lapse the whole appropriation: the report records none against them, which is not to say nothing was spent. From fiscal 2019 the universities' tuition and fee collections funds (University of Arizona, Arizona State, Northern Arizona) are printed this way every year, so their expended totals fall from fiscal 2018.",
    );
    expect(
      readerText(
        "no_expenditure_printed",
        "1 lines print no expenditure and lapse their whole net appropriation: the report records none against the line, which is not to say nothing was spent.",
      ),
    ).toBe(
      "One line of the report prints no expenditure and lapses the whole appropriation: the report records none against it, which is not to say nothing was spent.",
    );
  });
});

describe("a line's check note", () => {
  it("says why a row in capitals is an appropriation, and nothing for other notes", () => {
    expect(
      checksNote("note: a row in capitals read as an appropriation, the agency's total holding only with it"),
    ).toBe(
      "The report prints it in capitals, as it prints a fund's subtotal; it is read as an appropriation because the agency's lines add up to its total only with it.",
    );
    expect(
      checksNote("note: as printed, the fund's subtotal holding with it: expended + lapsed + carry-out 0 is not net 5"),
    ).toBe(
      "As the report prints it, its spent, lapsed and carried-out amounts come to $0, not the $5 available; it is kept as printed because the fund's subtotal adds up with it.",
    );
    expect(checksNote(null)).toBeNull();
    expect(checksNote("general 1,200 + other 0 != total 1,300")).toBeNull();
  });
});

const afrOf = (lines: number, general: number, expended: number) => ({
  lines,
  carry_in: 0,
  general,
  capital: 0,
  supplemental: 0,
  net: general,
  expended,
  lapsed: general - expended,
  carry_out: 0,
});

describe("an agency's opening", () => {
  it("gives the newest report's figures and the budget office's apart", () => {
    const v = agencyVitals([
      { fiscal_year: 2025, afr: afrOf(51, 1_600_000_000, 1_500_000_000) },
      {
        fiscal_year: 2026,
        executive_budget_actual: { thousands: 1_489_608.6, book: 2027, page: 105, source_url: null },
      },
      { fiscal_year: 2002, afr: afrOf(10, 565_900_000, 500_000_000) },
      { fiscal_year: 2004, afr: afrOf(12, 600_000_000, 590_000_000) },
    ]);
    expect(v.map((x) => [x.label, x.value, x.note])).toEqual([
      ["Reports held", "3", "fiscal 2002–2025; 22 years without"],
      ["Appropriated, fiscal 2025", "$1.6 billion", "with supplementals"],
      ["Expended, fiscal 2025", "$1.5 billion", "of $1.6 billion available"],
      ["Lines", "51", "in the fiscal 2025 report"],
      ["Budget office, fiscal 2026", "$1.5 billion", "its actual, counted differently"],
    ]);
  });
});
