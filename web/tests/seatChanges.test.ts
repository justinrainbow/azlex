import { describe, expect, it } from "vitest";
import { memberChange, memberNote, seatChangeWords, seatPlace } from "../src/routes/Session.tsx";
import { chamberSeats, majorityWords } from "../src/components/Hemicycle.tsx";

const hill = {
  chamber: "senate",
  name: "Harry W. Hill",
  district: null,
  counties: "Greenlee",
  person_id: "hill-h-w-8-senate",
  note: "resigned 1933-07-10; succeeded by C. C. Olney, seated 1933-07-18",
  partial_term: {
    inferred: false,
    left_mid_term: true,
    how: "resigned",
    left_date: "1933-07-10",
    replaced_by: "C. C. Olney",
    source: "both",
  },
};

describe("seat changes", () => {
  it("words a change with its dates", () => {
    expect(
      seatChangeWords({
        chamber: "senate",
        left: { name: "Harry W. Hill" },
        how: "resigned",
        left_date: "1933-07-10",
        successor: { name: "C. C. Olney" },
        seated_date: "1933-07-18",
      }),
    ).toBe("Harry W. Hill resigned Jul 10, 1933, succeeded by C. C. Olney, seated Jul 18, 1933");
    expect(seatChangeWords({ chamber: "house", left: { name: "A" }, how: "other", successor: { name: "B" } })).toBe(
      "A left, succeeded by B",
    );
    expect(
      seatChangeWords({
        chamber: "senate",
        district: 10,
        left: { name: "Sam Lena" },
        how: "declined to take the oath",
        left_date: "1975-01-20",
        successor: { name: "Thomas Moore" },
      }),
    ).toBe("Sam Lena declined to take the oath Jan 20, 1975, succeeded by Thomas Moore");
  });

  it("places a seat by district, else county", () => {
    expect(seatPlace({ chamber: "senate", district: null, county: "Greenlee" })).toBe("Senate, Greenlee County");
    expect(seatPlace({ chamber: "house", district: 4 })).toBe("House, district 4");
  });

  it("reads a sourced leaver's row as a change, not an inferred one", () => {
    expect(memberChange(hill)?.seated_date).toBe("1933-07-18");
    expect(memberChange({ ...hill, partial_term: { ...hill.partial_term, inferred: true } })).toBeNull();
  });

  it("notes a leaver and an added successor", () => {
    expect(memberNote({ ...hill, present: false })).toBe(
      "Not a member at this session. Resigned Jul 10, 1933; succeeded by C. C. Olney, seated Jul 18, 1933",
    );
    expect(
      memberNote({
        added: true,
        fills: { name: "Harry W. Hill" },
        partial_term: { seated_date: "1933-07-18" },
        present: false,
        not_member: { how: "resigned" },
      }),
    ).toBe(
      "Added, not on a printed roster: succeeded Harry W. Hill, seated Jul 18, 1933. Not a member at this session: resigned.",
    );
  });

  it("leaves a member gone by the session out of the seats", () => {
    const seats = chamberSeats(
      [
        { chamber: "senate", name: "C. C. Olney", present: false },
        { chamber: "senate", name: "Riley" },
      ],
      "senate",
    );
    expect(seats.map((x) => x.title)).toEqual(["Riley"]);
  });
});

describe("a leaver's seat", () => {
  it("stays theirs until the roster lists the successor", () => {
    const leaver = {
      chamber: "senate",
      name: "Earl C. Slipher",
      partial_term: { left_mid_term: true, replaced_by: "George Hochderffer" },
    };
    expect(chamberSeats([leaver], "senate")).toHaveLength(1);
    expect(chamberSeats([leaver, { chamber: "senate", name: "Deceased; George Hochderffer" }], "senate")).toHaveLength(
      1,
    );
    expect(chamberSeats([{ ...leaver, partial_term: { left_mid_term: true } }], "senate")).toHaveLength(0);
  });
});

it("does not say every seat when some parties are not known", () => {
  expect(
    majorityWords(
      [
        ["D", 15],
        ["", 4],
      ],
      "Senate",
      false,
    ),
  ).toBe("Democrats held every seat whose party is known, 15 of 19.");
});

it("keeps a lone word the note's other part also uses", () => {
  expect(memberNote({ note: "resigned; succeeded by B, seated 1934-11-26; appointed to succeed A (resigned)" })).toBe(
    "Resigned; succeeded by B, seated Nov 26, 1934; appointed to succeed A (resigned)",
  );
});
