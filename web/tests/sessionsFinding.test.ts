import { describe, expect, it } from "vitest";
import { sessionsFinding } from "../src/routes/Sessions.tsx";

describe("the sessions' finding", () => {
  it("counts the regular and special sessions and those with acts", () => {
    expect(sessionsFinding({ count: 244, regular: 58, special: 186, withActs: 213 })).toBe(
      "Of the 244 sessions, 58 were regular and 186 special; 213 have acts indexed.",
    );
    expect(sessionsFinding({ count: 2, regular: 2, special: 0, withActs: 2 })).toBe(
      "Of the 2 sessions, 2 were regular; every one has acts indexed.",
    );
  });
});
