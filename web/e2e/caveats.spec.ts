// A long caveat is never cut out of the page: a warning shows whole, and a very long note opens
// on its first part to the eye only, its rest still in the page for a screen reader and the printer.
import { expect, test } from "@playwright/test";

const long = (head: string, tail: string) => `${head} ${"word ".repeat(220)}${tail}`;

test("a long warning shows whole; a long note keeps its rest in the page", async ({ page }) => {
  await page.route(/\/api\/tool\/get_section\?/, async (route) => {
    const env = await (await route.fetch()).json();
    env.caveats = [
      ...env.caveats,
      { code: "snapshot_gap", text: long("A long warning.", "WARNING TAIL.") },
      { code: "ocr_text", text: long("A long note.", "NOTE TAIL.") },
    ];
    await route.fulfill({ json: env });
  });
  await page.goto("/ars/13-4517");
  // an entry's caveats are in the page twice, one copy shown at a time (on a narrow screen the warnings before the
  // figures and the notes folded after them, in the rail on a wide one): the one the reader sees is the one checked
  await expect(page.getByText("WARNING TAIL.").filter({ visible: true }).first()).toBeVisible();
  const fold = page.locator(".entry-notes:visible > summary");
  if (await fold.count()) await fold.first().click();
  const tail = page.locator(".caveats:visible .caveat-rest").filter({ hasText: "NOTE TAIL." }).first();
  await expect(tail).toBeAttached();
  await expect(tail).toHaveClass(/sr-only/);
  // on a phone the note opens on two lines with its own button hidden; More opens it, the button with it
  const note = page.locator(".caveats:visible > li").filter({ hasText: "A long note." }).first();
  const more = note.getByRole("button", { name: /^More of the note/ });
  if (await more.isVisible()) await more.click();
  // each such button is named for its note
  await note.getByRole("button", { name: /^Show the rest of the note “.+”$/ }).click();
  await expect(page.getByText("NOTE TAIL.", { exact: false }).filter({ visible: true }).first()).toBeVisible();
  // focus moves to the text the button showed
  await expect(page.locator(":focus")).toContainText("NOTE TAIL.");
});

// one page for each family of tools: where the tool's answer carries notes, the page shows them
const PAGES: [string, string, RegExp][] = [
  ["a section (get_section)", "/ars/13-4517", /get_section\?/],
  ["an act (get_act)", "/acts/56th-legislature-1st-regular-session/199", /get_act\?/],
  [
    "a session's floor votes (get_floor_votes)",
    "/sessions/56th-legislature-1st-regular-session?tab=votes",
    /get_floor_votes\?/,
  ],
  [
    "a session's members (get_legislature)",
    "/sessions/56th-legislature-1st-regular-session?tab=members",
    /get_legislature\?/,
  ],
  ["a search (search)", "/search?q=victims", /\/search\?/],
  ["a person (find_person, get_person)", "/people/bennett-ken-56-senate", /get_person\?|find_person\?/],
  ["a veto (get_vetoes)", "/vetoes/56th-legislature-1st-regular-session/HB2162", /get_vetoes\?/],
];

for (const [name, route, tool] of PAGES) {
  test(`the notes of ${name} are on the page`, async ({ page }) => {
    // the tool's own answer, awaited, and its caveats' codes: one of them must label a note on the page
    const answer = page.waitForResponse((res) => /\/api\/tool\//.test(res.url()) && tool.test(res.url()));
    await page.goto(route);
    const body = (await (await answer).json()) as { caveats?: { code: string }[] };
    const codes = new Set((body.caveats ?? []).map((c) => c.code));
    expect(codes.size, "the synthetic index gives this tool notes here").toBeGreaterThan(0);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.dataset.fetching), { timeout: 20_000 })
      .toBe("0");
    // each label carries its notes' codes in its title
    const shown = await page
      .locator(".caveat-label")
      .evaluateAll((els) => els.flatMap((e) => (e.getAttribute("title") ?? "").split(", ")));
    expect(
      shown.some((c) => codes.has(c)),
      `none of ${[...codes].join(", ")} among ${shown.join(", ")}`,
    ).toBe(true);
  });
}
