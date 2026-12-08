// The districts, their elections and who filed to run, on the test index's 2022 sample (tests/fixtures/elections_2022:
// the commission's figures for legislative districts 1, 2 and 13, those races' filings and canvass rows).
import { expect, test, type Page } from "@playwright/test";

const settled = (page: Page) =>
  expect.poll(() => page.evaluate(() => document.documentElement.dataset.fetching), { timeout: 20_000 }).toBe("0");

test("the map's list gives each district's counties and lean", async ({ page }) => {
  await page.goto("/districts");
  await settled(page);
  // the row by its link: "13" on a wide screen, "District 13" where the table stacks
  const row = page
    .locator("table.districts tbody tr")
    .filter({ has: page.locator('a[href="/districts/legislative/13"]') });
  await expect(row).toContainText("Maricopa");
  await expect(row).toContainText("R+1.6");
  // the counties are names only; their shares are on the district's own page
  await expect(row).not.toContainText("%");
});

test("a district shows its general elections and who filed to run", async ({ page }) => {
  await page.goto("/districts/legislative/13");
  await settled(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Legislative district 13\b/);

  const elections = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Elections on this map" }) });
  await expect(elections.getByRole("heading", { name: "2022 general election" })).toBeVisible();
  await expect(elections).toContainText("Elected: J.D. Mesnard, by 3,250 votes (3.5 points)");
  // the canvass prints Pawlik's party as DEN; the filing's party code gives the word
  const pawlik = elections.getByRole("row").filter({ hasText: "Jennifer Pawlik" });
  await expect(pawlik).toContainText("Democratic");
  await expect(pawlik).not.toContainText("DEN");
  // a winner the index ties to a roster member links to them
  await expect(elections.getByRole("link", { name: "Liz Harris" })).toHaveAttribute(
    "href",
    "/people/harris-liz-56-house",
  );

  const filed = page.locator("#filed");
  await expect(filed.getByRole("heading", { name: "Filed to run" })).toBeVisible();
  await expect(filed.getByLabel("Year")).toHaveValue("2022");
  await expect(filed).toContainText("3 filings for State Representative and 2 for State Senator");
  await expect(filed.locator("tbody tr")).toHaveCount(5);
  await expect(filed.getByRole("link", { name: "2022 General" }).first()).toHaveAttribute(
    "href",
    /^https:\/\/apps\.arizona\.vote\//,
  );
});

test("a district without a race held says so", async ({ page }) => {
  await page.goto("/districts/legislative/4");
  await settled(page);
  await expect(page.getByText("No general election on this map is held for this district.")).toBeVisible();
  await expect(page.getByText(/No candidate list held names this district on this map/)).toBeVisible();
});

test("the elections page narrows to a district", async ({ page }) => {
  await page.goto("/elections?year=2022&election=general&district=13");
  await settled(page);
  await expect(page.getByText("2 races, 5 candidates.")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Legislative district 13 on the 2022–2030 map" }).first(),
  ).toHaveAttribute("href", "/districts/legislative/13");
});

test("a legislator's page lists their filings and races", async ({ page }) => {
  await page.goto("/people/harris-liz-56-house");
  await settled(page);
  await expect(page.getByRole("heading", { name: "Filed to run" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "State Representative, district 13" }).first()).toBeVisible();
});
