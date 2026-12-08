// A session's weeks: the days binned from convening, and the chart's title from what they show.
import { describe, expect, it } from "vitest";
import { type Timeline, timelineFinding, weeksOf } from "../src/components/SessionTimeline.tsx";

const day = (date: string, senate: number, house: number, vetoes = 0) => ({
  date,
  roll_calls: { senate, house },
  vetoes,
});
const held = { roll_calls: true, vetoes: true, acts_signed: true };
const t = (dates: Timeline["dates"], h = held): Timeline => ({
  session: "s",
  held: h,
  undated: { roll_calls: 0, vetoes: 0, acts_signed: 0 },
  dates,
});

describe("a session's weeks", () => {
  it("bins each day into its week from convening, through sine die", () => {
    const w = weeksOf(
      t([day("2023-01-09", 1, 0), day("2023-01-16", 2, 3), day("2023-01-22", 0, 1, 2)]),
      "2023-01-09",
      "2023-02-06",
    );
    expect(w.map((x) => x.start)).toEqual(["2023-01-09", "2023-01-16", "2023-01-23", "2023-01-30", "2023-02-06"]);
    expect(w.map((x) => x.rollCalls)).toEqual([1, 6, 0, 0, 0]);
    expect(w[1].vetoes).toBe(2);
  });

  it("titles the chart with the busiest week and the months most vetoes came in", () => {
    const w = weeksOf(
      t([
        day("2023-02-14", 100, 105),
        day("2023-04-03", 10, 0, 20),
        day("2023-05-19", 0, 0, 22),
        day("2023-02-16", 0, 0, 13),
      ]),
      "2023-01-09",
      "2023-07-31",
    );
    expect(
      timelineFinding(w, {
        held,
        dates: [
          day("2023-02-14", 100, 105),
          day("2023-04-03", 10, 0, 20),
          day("2023-05-19", 0, 0, 22),
          day("2023-02-16", 0, 0, 13),
        ],
      }),
    ).toBe("The floor was busiest the week of Feb 13, 2023, with 205 roll calls; most vetoes came in April and May.");
  });

  it("says nothing of roll calls a session does not hold, and of one veto as one", () => {
    const h = { roll_calls: false, vetoes: true, acts_signed: true };
    // March 1 falls in the week from February 25: the month is the veto's own
    const dates = [day("1985-03-01", 0, 0, 1)];
    const w = weeksOf(t(dates, h), "1985-01-14", "1985-05-01");
    expect(timelineFinding(w, { held: h, dates })).toBe("The one veto came in March.");
  });
});
