import { describe, expect, it } from "vitest";
import { nameFromKey, personSubject, surname } from "../src/routes/Person.tsx";

describe("nameFromKey", () => {
  it("reads the name an address was made from", () => {
    expect(nameFromKey("moore-tom-32-senate")).toBe("moore tom");
    expect(nameFromKey("arsdell-madelene-32-senate")).toBe("arsdell madelene");
    expect(nameFromKey("gibbings-f-t-30-house")).toBe("gibbings f t");
  });
  it("leaves an address of another shape as words", () => {
    expect(nameFromKey("someone")).toBe("someone");
  });
});

describe("personSubject", () => {
  it("names a longer full name and an earlier address", () => {
    expect(personSubject({ name: "Tom Moore", full_name: "Thomas Moore" })).toBe(
      "The State Library's records give the full name Thomas Moore.",
    );
    expect(personSubject({ name: "Tom Moore", full_name: "Tom Moore" })).toBeNull();
    expect(personSubject({ name: "Thomas Moore", full_name: "Thomas F. Moore, Jr." })).toBe(
      "The State Library's records give the full name Thomas F. Moore, Jr.",
    );
    expect(personSubject({ name: "Thomas Moore" }, "moore-tom-32-senate")).toMatch(
      /^The address you followed, \/people\/moore-tom-32-senate, /,
    );
  });
});

describe("surname", () => {
  it("takes a comma form's surname, else the name's last word", () => {
    expect(surname({ name: "Thomas Moore", name_printed: "Moore, Thomas" })).toBe("Moore");
    expect(surname({ name: "Thomas Moore", name_printed: "THOMAS MOORE" })).toBe("Moore");
    expect(surname({ name: "Arthur J. Hubbard Sr" })).toBe("Hubbard");
  });
});
