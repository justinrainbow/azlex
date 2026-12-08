// axe-core over the pages, in the same two browsers as the smoke tests (desktop, and a 320px phone): WCAG 2.2 AA and
// axe's best practices, no violations allowed. The synthetic index gives every page something to show.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

type Violation = { id: string; impact: string | null; help: string; nodes: { target: string[]; html: string }[] };

/** The violations axe finds on the page as it stands, each with the elements it points at. */
async function violations(page: Page): Promise<string[]> {
  await page.evaluate(AXE);
  const found: Violation[] = await page.evaluate(
    async (tags) =>
      (
        await (window as unknown as { axe: { run: Function } }).axe.run(document, {
          runOnly: { type: "tag", values: tags },
        })
      ).violations,
    TAGS,
  );
  return found.map(
    (v) =>
      `[${v.impact}] ${v.id}: ${v.help}\n${v.nodes.map((n) => `    ${n.target.join(" ")}  ${n.html.slice(0, 120)}`).join("\n")}`,
  );
}

// one route for each kind of page, with the week's additions (bills in search, fiscal notes, strikers, amendments),
// and the pages that draw a chart
const ROUTES: [string, string][] = [
  ["the front page", "/"],
  ["index status", "/status"],
  ["search, all kinds", "/search?q=victims"],
  ["search, bills", "/search?q=victims&kind=bills"],
  ["a section", "/ars/13-4517"],
  ["sessions, with the party-control chart", "/sessions"],
  ["a session", "/sessions/56th-legislature-1st-regular-session"],
  ["a session's votes", "/sessions/56th-legislature-1st-regular-session?tab=votes"],
  ["a session's strikers", "/sessions/56th-legislature-1st-regular-session?tab=strikers"],
  ["a session's fiscal notes", "/sessions/56th-legislature-1st-regular-session?tab=fiscal"],
  ["a bill", "/bills/56th-legislature-1st-regular-session/SB1454"],
  ["an act", "/acts/56th-legislature-1st-regular-session/199"],
  ["people", "/people?name=Bennett"],
  ["a person", "/people/bennett-ken-56-senate"],
  ["compilations, with the heat map", "/compilations"],
  ["ballot measures, with the plot", "/ballot-measures"],
  ["elections, with the margins", "/elections"],
  ["districts", "/districts"],
  ["appropriations, with the budget story", "/appropriations"],
  ["the Governor's budget", "/appropriations/governor"],
  ["sources", "/sources"],
  // the rest of the kinds of page: a title, a comparison, the status pages, the detail pages
  ["a title", "/titles/13"],
  ["a section's comparison", "/ars/13-4517/diff?a=2003&b=2025"],
  ["the pipeline", "/pipeline"],
  ["an agency's money", "/appropriations/agency/EDA"],
  ["a district", "/districts/legislative/13"],
  ["a proposition", "/ballot-measures/2022/309"],
  ["a veto", "/vetoes/56th-legislature-1st-regular-session/HB2162"],
  ["a governor's message", "/messages/56th-legislature-1st-regular-session"],
  ["the Attorney General's opinions", "/opinions?from=1900"],
  ["an opinion with its text", "/opinions/I13-008"],
  ["an opinion whose text is held back", "/opinions/76-17"],
  ["scheduled repeals", "/repeals"],
  ["voter-protected sections", "/voter-protected"],
  ["a proposition with its pamphlet", "/ballot-measures/2024/311"],
];

// each page in both palettes, light and dark
const THEMES: [string, { scheme: string }][] = [
  ["light", { scheme: "light" }],
  ["dark", { scheme: "dark" }],
];

/** Waits until no tool call has been in flight for a moment (one call ending can leave the count at 0 just before
 * the next starts): the loaded page, not its skeleton. */
async function loaded(page: Page) {
  const idle = () => page.evaluate(() => document.documentElement.dataset.fetching === "0");
  await expect
    .poll(
      async () => {
        if (!(await idle())) return false;
        await page.waitForTimeout(400);
        return idle();
      },
      { timeout: 20_000 },
    )
    .toBe(true);
}

// one test for each page in each palette: a slow page is not one long test, and a failure names its palette
for (const [name, route] of ROUTES) {
  for (const [label, t] of THEMES) {
    test(`axe: ${name}, ${label}`, async ({ page }) => {
      await page.goto(route);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await loaded(page);
      await page.evaluate(({ scheme }) => {
        document.documentElement.dataset.scheme = scheme;
      }, t);
      expect(await violations(page)).toEqual([]);
    });
  }
}

// a note opened over the page (hover content axe never sees closed): pinned, in each palette
for (const [label, t] of THEMES) {
  test(`axe: an open note, ${label}`, async ({ page }, info) => {
    test.skip(info.project.name === "phone", "the note is pinned by a desktop click");
    await page.goto("/sessions");
    await loaded(page);
    await page.evaluate(({ scheme }) => {
      document.documentElement.dataset.scheme = scheme;
    }, t);
    await page.locator(".info-btn").first().click();
    await expect(page.locator(".info-pop").first()).toBeVisible();
    expect(await violations(page)).toEqual([]);
  });
}
