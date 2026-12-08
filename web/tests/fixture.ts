// A test's partial record as the full type a function takes: only the fields the test gives are written, and each of
// them is type-checked, unlike a cast to any.

/** `fields` as a `T`, the fields not given left out. */
export const fixture = <T>(fields: Partial<T>): T => fields as T;
