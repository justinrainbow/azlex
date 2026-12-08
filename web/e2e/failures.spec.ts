// A failed call is said where its answer would be, never shown as "nothing held": each block
// that once returned nothing, or "No winner marked", on an error gets the index's 503 and must say so.
import { expect, test, type Page } from "@playwright/test";

/** Every call to `tool` (matching `also`, where given) fails as a locked index does. */
const failing = (page: Page, tool: string, also?: RegExp) =>
  page.route(new RegExp(`/api/tool/${tool}\\?`), (route) =>
    also && !also.test(route.request().url())
      ? route.fallback()
      : route.fulfill({ status: 503, json: { error: "Error executing tool: database is locked" } }),
  );

test("a bill's votes and sponsors that fail to load say so (BillVotes)", async ({ page }) => {
  await failing(page, "get_floor_votes");
  await failing(page, "get_sponsors");
  await page.goto("/vetoes/56th-legislature-1st-regular-session/HB2162");
  await expect(
    page.getByRole("alert").filter({ hasText: "Could not read the votes and sponsors of HB 2162." }),
  ).toBeVisible();
});

test("an act's appropriations that fail to load say so (ActAppropriations)", async ({ page }) => {
  await failing(page, "get_appropriations", /chapter=/);
  await page.goto("/acts/56th-legislature-1st-regular-session/199");
  await expect(
    page.getByRole("alert").filter({ hasText: "Could not read the appropriations tied to this act." }),
  ).toBeVisible();
});

test("a session's budget acts that fail to load say so (SessionBudget)", async ({ page }) => {
  await failing(page, "get_appropriations");
  await page.goto("/acts/56th-legislature-1st-regular-session");
  await expect(page.getByRole("alert").filter({ hasText: "Could not read the session's budget acts." })).toBeVisible();
  await page.goto("/sessions/56th-legislature-1st-regular-session");
  await expect(page.getByText("Could not read the session's budget acts.")).toBeVisible();
});

test("a person's filings that fail to load say so (PersonFilings)", async ({ page }) => {
  await failing(page, "find_person");
  await page.goto("/people/bennett-ken-56-senate");
  await expect(page.getByRole("alert").filter({ hasText: "Could not read this person's filings." })).toBeVisible();
});

test("a race that fails to load is not read as no winner (NotWon)", async ({ page }) => {
  // a loss the index does not settle (an older index: no race_winner_marked), so the race is read
  await page.route(/\/api\/tool\/get_election_results\?.*person_id=/, (route) =>
    route.fulfill({
      json: {
        result: {
          candidates: [
            {
              election: "2022 General",
              election_year: 2022,
              office: "State Senator",
              district: 1,
              party: "REP",
              candidate: "Ken Bennett",
              write_in: false,
              winner: false,
              votes: 1000,
              person_id: "bennett-ken-56-senate",
            },
          ],
        },
        coverage: {},
        caveats: [],
      },
    }),
  );
  await failing(page, "get_election_results", /office=/);
  await page.goto("/people/bennett-ken-56-senate");
  await expect(page.getByText("Could not read the race.")).toBeVisible();
  await expect(page.getByText("No winner marked in this race")).toHaveCount(0);
});

test("a page that cannot be drawn says so, and the rest of the app still works (PageError)", async ({ page }) => {
  await page.route(/\/api\/tool\/get_section\?/, (route) =>
    route.fulfill({ json: { result: { section: "13-4517", versions: "not a list" }, coverage: {}, caveats: [] } }),
  );
  await page.goto("/ars/13-4517");
  await expect(page.getByRole("alert").filter({ hasText: "Could not read this page." })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "This page could not be shown" })).toBeVisible();
  // Try again reads the answer anew: the route now answers properly, and the page draws
  await page.unroute(/\/api\/tool\/get_section\?/);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("13-4517");
  await page.goto("/sessions");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("a bill's votes that fail to load are said beside its sponsors", async ({ page }) => {
  await failing(page, "get_floor_votes");
  await page.goto("/vetoes/56th-legislature-1st-regular-session/HB2162");
  await expect(page.getByText("Could not read the floor votes on HB 2162.")).toBeVisible();
  await expect(page.getByText("No floor roll call on HB 2162 is held.")).toHaveCount(0);
});

test("a bill's sponsors that fail to load are said beside its votes, which still show", async ({ page }) => {
  await failing(page, "get_sponsors");
  await page.goto("/vetoes/56th-legislature-1st-regular-session/HB2162");
  await expect(page.getByText("Could not read the sponsors of HB 2162.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Names on each vote, on the HB 2162 page" })).toBeVisible();
});

test("a session's recesses that fail to load are said, not taken for none", async ({ page }) => {
  await failing(page, "coverage", /recesses=true/);
  await page.goto("/sessions/56th-legislature-1st-regular-session");
  await expect(page.getByText("Could not read the session's recesses.")).toBeVisible();
});

test("races tied by name that fail to load are said beside the races that did", async ({ page }) => {
  await failing(page, "find_person");
  await page.goto("/people/bennett-ken-56-senate");
  await expect(page.getByRole("alert").filter({ hasText: "Could not read this person's filings." })).toBeVisible();
});

test("a person's section that fails keeps its place, so the page's contents still lead to it", async ({ page }) => {
  await failing(page, "get_election_results", /person_id=/);
  await page.goto("/people/bennett-ken-56-senate");
  await expect(page.locator("#races").getByRole("alert")).toBeVisible();
});
