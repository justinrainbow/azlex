import { describe, expect, it } from "vitest";
import { nearServed } from "../src/routes/People.tsx";

describe("a name close to one that matched nothing", () => {
  it("says where and when the person served", () => {
    expect(
      nearServed({
        person_id: "kunasek-carl-36-house",
        name: "Carl J. Kunasek",
        kind: "legislator",
        chambers: ["house", "senate"],
        first_year: 1983,
        last_year: 1990,
      }),
    ).toBe("the House and Senate, 1983–1990");
    expect(
      nearServed({
        person_id: null,
        name: "Jane Doe",
        kind: "official",
        office: "Secretary of State",
        first_year: 1991,
        last_year: 1991,
      }),
    ).toBe("Secretary of State, 1991");
  });
});
