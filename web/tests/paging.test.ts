import { afterEach, describe, expect, it, vi } from "vitest";
import { allPages } from "../src/api.ts";

afterEach(() => vi.unstubAllGlobals());

describe("allPages", () => {
  it("reads a list to its end by each page's next offset, and drops the cut notes", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      asked.push(url);
      const offset = Number(new URL(url, "http://x").searchParams.get("offset") ?? 0);
      const rows = offset === 0 ? [1, 2] : offset === 2 ? [3, 4] : [5];
      const cut = offset < 4 ? [{ code: "truncated", text: "5 lines match", next_offset: offset + 2 }] : [];
      return new Response(
        JSON.stringify({ result: rows, coverage: {}, caveats: [{ code: "ocr_text", text: "x" }, ...cut] }),
      );
    });
    const env = await allPages("get_appropriations", { fiscal_year: 2024, limit: 2 });
    expect(env.result).toEqual([1, 2, 3, 4, 5]);
    expect(env.caveats.map((c) => c.code)).toEqual(["ocr_text"]);
    expect(asked).toHaveLength(3);
    expect(asked[1]).toContain("offset=2");
  });
});
