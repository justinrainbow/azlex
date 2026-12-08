import type { SeatRow } from "../src/components/PartyControl.tsx";
import { describe, expect, it } from "vitest";
import { chamberSeats, layout, memberParty, partiesOf, partySplit, voteSeats } from "../src/components/Hemicycle.tsx";

describe("hemicycle", () => {
  it("places one dot per seat, left to right, above the baseline", () => {
    for (const n of [1, 19, 30, 35, 60]) {
      const { points, r } = layout(n);
      expect(points).toHaveLength(n);
      expect(r).toBeGreaterThan(0);
      for (const p of points) expect(p.y).toBeLessThanOrEqual(1e-9);
    }
    const { points } = layout(30);
    expect(points[0].x).toBeLessThan(0);
    expect(points[29].x).toBeGreaterThan(0);
  });

  it("spaces the seats along a row as far apart as the rows are", () => {
    for (const n of [19, 30, 31, 59, 60, 62]) {
      const { points } = layout(n);
      // each dot's nearest neighbour: alike across the diagram when the spacing is even
      const near = points.map((a) =>
        Math.min(...points.filter((b) => b !== a).map((b) => Math.hypot(a.x - b.x, a.y - b.y))),
      );
      expect(Math.max(...near) / Math.min(...near)).toBeLessThan(1.35);
    }
  });

  const members = [
    { chamber: "senate", name: "A", party: "R", district: 1, person_id: "a" },
    { chamber: "senate", name: "B", party: "D", district: 9, person_id: "b", partial_term: { left_mid_term: true } },
    { chamber: "senate", name: "C", party: "D", district: 9, person_id: "c" },
    { chamber: "senate", name: "D", party: "D", district: 5, person_id: "d" },
    { chamber: "house", name: "E", party: "R", district: 2, person_id: "e" },
  ];

  it("gives a seat left mid-term to the successor, Democrats first", () => {
    const seats = chamberSeats(members, "senate");
    expect(seats.map((s) => s.person_id)).toEqual(["d", "c", "a"]);
  });

  it("joins a roll call's names to the roster's parties and splits them", () => {
    const seats = voteSeats(
      {
        yes: [
          { printed: "A", person_id: "a" },
          { printed: "C", person_id: "c" },
        ],
        no: [{ printed: "D", person_id: "d" }],
        "not voting": [{ printed: "Unmatched" }],
      },
      partiesOf(members),
    );
    // Democrats' yes at the left end, then their no; the unmatched name in the middle; Republicans' yes at the right
    expect(seats.map((s) => `${s.party}:${s.mark}`)).toEqual(["D:filled", "D:ring", ":pale", "R:filled"]);
    expect(partySplit(seats)).toEqual([
      ["D", { yes: 1, no: 1, other: 0 }],
      ["", { yes: 0, no: 0, other: 1 }],
      ["R", { yes: 1, no: 0, other: 0 }],
    ]);
  });
});

const seatRow = (seats: SeatRow["seats"]) => ({
  slug: "56th-legislature-1st-regular-session",
  year: 2023,
  legislature: 56,
  session: "1st Regular Session",
  seats,
});

describe("party control", () => {
  it("takes one session per legislature, its first with a roster of its own", async () => {
    const { byLegislature, seatWords } = await import("../src/components/PartyControl.tsx");
    const seats = { senate: { D: 13, R: 17 } };
    const rows = byLegislature([
      { slug: "57-1r", year: 2025, legislature: 57, session: "1st Regular Session", seats },
      { slug: "57-2r", year: 2026, legislature: 57, session: "2nd Regular Session", seats },
      { slug: "56-1s", year: 2023, legislature: 56, session: "1st Special Session", seats, seats_from: "56-1r" },
      { slug: "1-r", year: 1912, legislature: 1, session: "Regular Session" },
    ]);
    expect(rows.map((r) => r.slug)).toEqual(["57-1r"]);
    expect(seatWords(seats.senate)).toBe("Republicans 17, Democrats 13");
  });

  it("gives a chamber's split in words, with the roster's total where it is off", async () => {
    const { chamberWords } = await import("../src/components/PartyControl.tsx");
    expect(chamberWords(seatRow({ senate: { D: 14, R: 16 } }), "senate")).toBe("Republicans 16, Democrats 14");
    expect(chamberWords(seatRow({ house: { D: 29, R: 33 } }), "house")).toBe(
      "Republicans 33, Democrats 29 (the roster lists 62 of the 60 seats)",
    );
    expect(chamberWords(seatRow({}), "house")).toBe("not known");
  });
});

describe("memberParty", () => {
  it("spells out a roster's party code, and keeps one it does not know", () => {
    expect(memberParty("R")).toBe("Republican");
    expect(memberParty("D")).toBe("Democrat");
    expect(memberParty("Prog")).toBe("Prog");
    expect(memberParty(null)).toBe("not listed");
  });
});
