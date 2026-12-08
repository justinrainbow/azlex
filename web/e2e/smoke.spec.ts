// Smoke tests in a real browser: the dashboard loads, a search finds a section, the section opens; every screen
// renders without a console error and, at phone width, without scrolling the page sideways.
import { expect, test, type Page } from "@playwright/test";

/** Console errors and uncaught exceptions while the test runs. */
function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("dashboard, search, section", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/status");
  await expect(page.getByRole("heading", { level: 1, name: "Index status" })).toBeVisible();
  await expect(page.getByText("Sections", { exact: true })).toBeVisible();

  await page.getByRole("searchbox", { name: "Find a section or search" }).fill("same paragraph");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/search/);
  const hit = page.getByRole("link", { name: "§ 13-4517" }).first();
  await expect(hit).toBeVisible();

  await hit.click();
  await expect(page).toHaveURL(/\/ars\/13-4517/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("13-4517");
  await expect(page.locator(".statute").first()).toContainText("Same paragraph");
  await expect(page).toHaveTitle(/^§ 13-4517 .* \| azlex$/);
  expect(errors).toEqual([]);
});

test("a search that is only a citation shows the section it cites, with no snippet", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/search?q=A.R.S.%20%C2%A7%2013-4517(A)");
  await expect(page.getByRole("heading", { level: 2, name: /^Statutes \(1\)$/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "§ 13-4517" })).toBeVisible();
  await expect(page.getByText(/^The search is a citation/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("the Bills tab finds a bill that never passed, and one that did, by title words", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/search?q=never%20enacted&kind=bills");
  // the heading counts the hits against the search's own total; one bill matches, so no "newest of"
  await expect(page.getByRole("heading", { level: 2, name: /^Bills \(1\)$/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Show the next/ })).toHaveCount(0);
  const hit = page.getByRole("link", { name: "SB 1999" }).first();
  await expect(hit).toBeVisible();
  await expect(page.getByText("no act of that session is held for it").first()).toBeVisible();

  await page.goto("/search?q=victims&kind=bills");
  await expect(page.getByRole("link", { name: "SB 1454" }).first()).toBeVisible();
  const became = page.getByRole("link", { name: /^became Laws 2023, ch\. 199/ });
  await expect(became).toBeVisible();
  await became.click();
  await expect(page).toHaveURL(/\/acts\/56th-legislature-1st-regular-session\/199/);
  expect(errors).toEqual([]);
});

test("the session's Fiscal notes tab and the Strikers tab's Proposed view say in words when nothing is held", async ({
  page,
}) => {
  const errors = watchErrors(page);
  await page.goto("/sessions/56th-legislature-1st-regular-session?tab=fiscal");
  await expect(page.getByRole("tab", { name: "Fiscal notes" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText(/No fiscal note of this session is held|JLBC wrote/).first()).toBeVisible();

  await page.goto("/sessions/56th-legislature-1st-regular-session?tab=strikers&strikers=proposed");
  await expect(page.getByRole("radio", { name: "Proposed" })).toBeChecked();
  await expect(
    page.getByText(/No strike-everything amendment offered this session is held|were offered this session/).first(),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("a bill page without a fiscal note says so, and shows no estimate row", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/bills/56th-legislature-1st-regular-session/SB1454");
  // the Same subject row searches bills by the short title's first clause
  const same = page.getByRole("link", { name: /^Bills titled “victims' rights”/ });
  await expect(same).toBeVisible();
  await expect(same).toHaveAttribute("href", /\/search\?q=victims'%20rights&kind=bills$/);
  await expect(page.getByRole("heading", { level: 2, name: /^Fiscal notes/ })).toBeVisible();
  await expect(page.getByText(/No fiscal note on SB 1454 is held/)).toBeVisible();
  await expect(page.getByText("JLBC's estimate")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("at phone width a bill's notes fold under its figures, and its chapter is a link from them", async ({ page }) => {
  const errors = watchErrors(page);
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto("/bills/56th-legislature-1st-regular-session/SB1454");
  const notes = page.locator(".entry-main .entry-notes");
  await expect(notes.locator("summary")).toHaveText(/^\d+ notes? on this page$/);
  await expect(notes).not.toHaveAttribute("open");
  await notes.locator("summary").click();
  await expect(notes.locator(".caveats > li").first()).toBeVisible();
  // the opening's figures come before the notes
  const vitals = await page.locator(".entry-main .vitals").boundingBox();
  const fold = await notes.boundingBox();
  expect(vitals!.y).toBeLessThan(fold!.y);
  expect(errors).toEqual([]);
});

test("an act's page offers the subject's run of bills, and a veto's heading carries the year", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/acts/56th-legislature-1st-regular-session/199");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("ch. 199");
  await expect(page.getByRole("link", { name: /^Bills titled “/ }).first()).toBeVisible();

  // the synthetic veto has no staff summary, so no title and no subject link; the heading still carries the year
  await page.goto("/vetoes/56th-legislature-1st-regular-session/HB2162");
  // the almanac keys the heading by its year: "Veto of HB 2162 2023"
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Veto of HB 2162 \d{4}$/);
  expect(errors).toEqual([]);
});

test("a slow answer shows a skeleton, announced to screen readers", async ({ page }) => {
  await page.route("**/api/tool/get_section*", async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.goto("/ars/13-4517");
  const sk = page.getByRole("status").filter({ hasText: "Reading § 13-4517…" });
  await expect(sk).toBeVisible();
  await expect(sk).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("13-4517");
});

test("the front page: the record's parts, and its box opens a section, a bill or a search", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Arizona's statutes and session laws" })).toBeVisible();
  // the header's quick find stands aside: the page's own box is the one field
  await expect(page.getByRole("searchbox", { name: "Find a section or search" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Session laws", exact: true })).toBeVisible();
  await page.keyboard.press("/");
  const box = page.getByRole("searchbox", { name: "A section, a bill and its year, a legislator, or words" });
  await expect(box).toBeFocused();
  await box.fill("SB 1454 2023");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/bills\/56th-legislature-1st-regular-session\/SB1454$/);
  await page.goto("/");
  await box.fill("§ 13-4517");
  await page.getByRole("button", { name: "Look up" }).click();
  await expect(page).toHaveURL(/\/ars\/13-4517$/);
  expect(errors).toEqual([]);
});

test("a section number in the quick find opens the section", async ({ page }) => {
  await page.goto("/sessions");
  await page.getByRole("searchbox", { name: "Find a section or search" }).fill("A.R.S. 13-4517");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/ars\/13-4517$/);
});

test("the light/dark toggle switches and is remembered", async ({ page }) => {
  await page.goto("/");
  const html = page.locator("html");
  const before = await html.getAttribute("data-scheme");
  await page.getByRole("button", { name: /Switch to (light|dark) mode/ }).click();
  const after = await html.getAttribute("data-scheme");
  expect(after).not.toBe(before);
  await page.reload();
  await expect(html).toHaveAttribute("data-scheme", after!);
});

test("a name search lists legislators, and one opens to the career", async ({ page }) => {
  await page.goto("/people?name=Bennett");
  // his filings and races link to him too; the legislators' list is the one asked about
  await page
    .locator("section.card", { has: page.getByRole("heading", { name: "Legislators" }) })
    .getByRole("link", { name: "Ken Bennett" })
    .click();
  await expect(page).toHaveURL(/\/people\/bennett-ken-56-senate$/);
  // the name, then the years it is keyed by (the almanac's entry)
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Ken Bennett\b/);
  await expect(page.locator(".person-sessions").getByRole("link", { name: "1st Regular Session" })).toBeVisible();
});

test("an opinion found by its number opens with its text; a scan's opinion links its scan", async ({ page }) => {
  await page.goto("/opinions");
  await page.getByRole("searchbox", { name: "Words or an opinion's number" }).fill("I13-008");
  await page.getByRole("button", { name: "Find" }).click();
  await page.getByRole("link", { name: "I13-008" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Opinion I13-008");
  await expect(page.getByText(/^Question Presented:/)).toBeVisible();
  await expect(page.getByRole("link", { name: "16-544" })).toBeVisible();
  await page.goto("/opinions/76-17");
  await expect(page.getByRole("heading", { name: "The opinion" })).toBeVisible();
  await expect(page.getByText(/in copyright/)).toHaveCount(0);
  await expect(page.getByRole("link", { name: /The scan at Arizona Memory/ })).toBeVisible();
});

test("the districts page looks a place up, and says in words when none is held", async ({ page }) => {
  await page.goto("/districts");
  await page.getByRole("searchbox", { name: "The districts of a city or town" }).fill("Nowhere");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page).toHaveURL(/place=Nowhere/);
  await expect(
    page.getByText("No city, town or census place named “Nowhere” is held.", { exact: false }),
  ).toBeVisible();
});

test("a proposition's page gives its publicity pamphlet's facts and link, and none where none is held", async ({
  page,
}) => {
  await page.goto("/ballot-measures/2024/311");
  const card = page.locator("section.card", { has: page.getByRole("heading", { name: "Publicity pamphlet" }) });
  await expect(card.getByText(/pages 1–5, with 2 arguments for/)).toBeVisible();
  await expect(card.getByRole("link", { name: /The pamphlet at Arizona Memory/ })).toBeVisible();
  await expect(card.getByRole("link", { name: "13-1204" })).toBeVisible();
  await expect(card.getByText(/shortened/)).toHaveCount(0);
  // the measure's text, the law put to the voters, opens under the facts
  await card.getByText("Text of the measure, as the pamphlet prints it").click();
  await expect(card.locator(".pamphlet-text .ocr")).toContainText("SENATE CONCURRENT RESOLUTION 1006");
  await page.goto("/ballot-measures/2022/308");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator(".skeleton")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Publicity pamphlet" })).toHaveCount(0);
});

test("a section's page lists the opinions whose text names it", async ({ page }) => {
  await page.goto("/ars/16-544");
  const list = page.locator("section.card", {
    has: page.getByRole("heading", { name: /Attorney General opinions naming it/ }),
  });
  await expect(list.getByRole("link", { name: "I13-008" })).toBeVisible();
});

test("a session's Strikers tab says in words when none is held", async ({ page }) => {
  await page.goto("/sessions/56th-legislature-1st-regular-session?tab=strikers");
  await expect(page.getByRole("tab", { name: "Strikers" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toContainText(
    "No strike-everything amendment adopted this session is held.",
  );
});

test("a section's page says in words when no adopted amendment names it", async ({ page }) => {
  await page.goto("/ars/13-4517");
  const sec = page.locator("section.card", {
    has: page.getByRole("heading", { name: "Adopted amendments naming it" }),
  });
  await expect(sec).toContainText("No adopted amendment names this section.");
});

test("a section's crumb opens its title's contents at its chapter", async ({ page }) => {
  await page.goto("/ars/13-4517");
  await page
    .locator(".crumbs")
    .getByRole("link", { name: /Title 13/ })
    .click();
  await expect(page).toHaveURL(/\/titles\/13\?year=\d+#chapter-36$/);
  await expect(page.locator("details#chapter-36")).toHaveAttribute("open", "");
  await expect(page.locator("#chapter-36").getByRole("link", { name: "§ 13-4517" })).toBeVisible();
});

test("an act's bill opens the bill page, which links back to the act", async ({ page }) => {
  await page.goto("/acts/56th-legislature-1st-regular-session");
  await page.getByRole("link", { name: "SB 1454" }).click();
  await expect(page).toHaveURL(/\/bills\/56th-legislature-1st-regular-session\/SB1454$/);
  await expect(page.getByRole("heading", { level: 1, name: "SB 1454" })).toBeVisible();
  // the act is a link from the opening's "Became" figure
  await expect(page.getByRole("link", { name: "Ch. 199", exact: true })).toBeVisible();
  // a roll call opens to the names: a linked one goes to the person, an unlinked one stays as printed
  await page.locator("summary", { hasText: "Senate, third reading" }).click();
  await expect(page.locator(".vote-names").getByText("Doe")).toBeVisible();
  await page.locator(".vote-names").getByRole("link", { name: "Ken Bennett" }).click();
  await expect(page).toHaveURL(/\/people\/bennett-ken-56-senate$/);
  await expect(page.getByRole("heading", { name: "Measures sponsored" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Floor votes/ })).toBeVisible();
});

test("the compilations heat map works by keyboard: one tab stop, arrow keys, Enter opens the title that year", async ({
  page,
}) => {
  await page.goto("/compilations");
  const grid = page.getByRole("grid", { name: /by compilation year/ });
  await expect(grid).toBeVisible();
  await expect(grid.locator('[role=gridcell][tabindex="0"]')).toHaveCount(1);
  const first = grid.locator('[data-cell="0:0"]');
  await first.focus();
  await expect(first).toHaveAttribute("aria-label", /^Title \d+( \([^)]+\))?, \d{4}: /);
  await page.keyboard.press("ArrowRight");
  const second = grid.locator('[data-cell="0:1"]');
  await expect(second).toBeFocused();
  await expect(grid.locator('[role=gridcell][tabindex="0"]')).toHaveCount(1);
  await expect(page.locator(".tooltip")).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/titles\/\d+\?year=\d{4}/);
});

test("a compilation year's column heading opens its table, kept in the address", async ({ page }) => {
  await page.goto("/compilations");
  await page.getByRole("button", { name: "The 2003 compilation by title" }).click();
  await expect(page).toHaveURL(/year=2003/);
  await expect(page.getByRole("heading", { level: 2, name: /^2003 compilation/ })).toBeFocused();
});

test("a session's floor votes filter by result", async ({ page }) => {
  await page.goto("/sessions/56th-legislature-1st-regular-session?tab=votes");
  await expect(page.getByRole("link", { name: "HB 2162" })).toBeVisible();
  await page.getByRole("radio", { name: "Failed" }).check();
  await expect(page.getByRole("link", { name: "SB 1454" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "HB 2162" })).toBeVisible();
});

const SCREENS = [
  "/",
  "/status",
  "/compilations",
  "/sessions",
  "/sources",
  "/pipeline",
  "/search?q=same%20paragraph",
  "/ars/13-4517",
  "/titles/13",
  "/ars/13-4517?as_of=2003",
  "/sessions/56th-legislature-1st-regular-session",
  "/acts/56th-legislature-1st-regular-session",
  "/acts/56th-legislature-1st-regular-session/130",
  "/bills/56th-legislature-1st-regular-session/SB1454",
  "/sessions/56th-legislature-1st-regular-session?tab=votes",
  "/people",
  "/people?name=Bennett",
  "/people/bennett-ken-56-senate",
  "/districts",
  "/districts?kind=congressional",
  "/districts/legislative/6",
  "/districts/legislative/4?legislature=50",
  "/elections",
  "/elections?year=2024&election=primary&office=statewide",
  "/elections?year=2012&election=presidential-preference&office=statewide",
  "/bills/47th-legislature-2nd-regular-session/SB1339",
  "/ballot-measures",
  "/appropriations",
  "/appropriations/governor",
  "/opinions",
  "/opinions?from=1900",
  "/opinions/I13-008",
  "/repeals",
  "/voter-protected",
];

for (const path of SCREENS) {
  test(`renders ${path}`, async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // a skeleton stands in while a tool call is out; wait for every one to answer
    await expect(page.locator(".skeleton")).toHaveCount(0);
    // wide tables and the heat-map scroll inside their own wrapper; the page itself never does
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, "page scrolls sideways").toBeLessThanOrEqual(0);
    expect(errors).toEqual([]);
  });
}

test("an address no page answers says so and offers the statute it names", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/sections/13-4517");
  await expect(page.getByRole("heading", { level: 1, name: "No page at this address" })).toBeVisible();
  await page.getByRole("link", { name: "§ 13-4517" }).click();
  await expect(page).toHaveURL(/\/ars\/13-4517$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("13-4517");
  expect(errors).toEqual([]);
});

test("a veto the index does not hold says so in words and points to the bill", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/vetoes/56th-legislature-1st-regular-session/hb2999");
  await expect(page.getByRole("heading", { level: 1, name: "Veto of HB 2999" })).toBeVisible();
  await expect(
    page.getByText("No veto of HB 2999 is held for the 56th Legislature, 1st Regular Session."),
  ).toBeVisible();
  await expect(page.getByText("Not found.")).toHaveCount(0);
  await page.getByRole("link", { name: "HB 2999's page" }).click();
  await expect(page).toHaveURL(/\/bills\/56th-legislature-1st-regular-session\/hb2999$/);

  // a veto that is held prints the bill as the journals do, however the address spells it
  await page.goto("/vetoes/56th-legislature-1st-regular-session/hb2162");
  await expect(page.getByRole("heading", { level: 1, name: "Veto of HB 2162" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Names on each vote, on the HB 2162 page" })).toBeVisible();
  expect(errors).toEqual([]);
});

// the synthetic index holds no canvass, so a race test gives its own results: one candidate in a House race
const cand = (candidate: string, party: string, votes: number, winner: boolean) => ({
  election: "2024 General",
  election_year: 2024,
  office: "State Representative",
  district: 1,
  party,
  candidate,
  write_in: false,
  winner,
  votes,
  counties: { Yavapai: votes },
  checked: true,
  checks: null,
  page: 1,
  read: null,
  source_url: null,
  member_id: null,
  winner_by: "canvass",
});

test("a race's columns never draw over each other, and on a phone the party folds under the name", async ({
  page,
}, info) => {
  await page.route(/\/api\/tool\/get_election_results\?.*year=2024/, (route) =>
    route.fulfill({
      json: {
        result: {
          candidates: [
            cand("Selina Bliss with a long enough name to wrap", "REP", 81234, true),
            cand("Quang H. Nguyen", "REP", 80111, true),
            cand("Someone Else", "DEM", 50222, false),
          ],
        },
        coverage: {},
        caveats: [],
      },
    }),
  );
  await page.goto("/elections?year=2024");
  const table = page.locator(".race-table").first();
  await expect(table).toBeVisible();
  const overlaps = await table.evaluate((t) => {
    const cells = [...t.querySelectorAll("tbody tr:first-child td")]
      .map((td) => td.getBoundingClientRect())
      .filter((r) => r.width > 0);
    return cells.slice(1).filter((r, i) => r.left < cells[i].right - 1).length;
  });
  expect(overlaps).toBe(0);
  const phone = info.project.name === "phone";
  await expect(table.locator("th", { hasText: "Party" })).toBeVisible({ visible: !phone });
  await expect(table.locator(".race-fold").first()).toBeVisible({ visible: phone });
});

test("the pages: on a phone all in a drawer that opens, holds focus, closes on Escape and on a link", async ({
  page,
}, info) => {
  const errors = watchErrors(page);
  await page.goto("/people");
  const menu = page.getByRole("button", { name: "Pages" });
  if (info.project.name !== "phone") {
    // the bar holds the law's ten pages; the index's own pages are in the drawer at every width
    const bar = page.getByRole("navigation", { name: "Pages" });
    for (const name of ["Elections", "Opinions", "Repeals", "Voter-protected"])
      await expect(bar.getByRole("link", { name, exact: true })).toBeVisible();
    await expect(bar.getByRole("link", { name: "Sources" })).toHaveCount(0);
    await menu.click();
    const drawer = page.getByRole("dialog", { name: "Pages" });
    await expect(drawer.getByRole("link", { name: "Sources" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    return;
  }
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await menu.click();
  const drawer = page.getByRole("dialog", { name: "Pages" });
  await expect(drawer).toBeVisible();
  await expect(menu).toHaveAttribute("aria-expanded", "true");
  await expect(drawer.getByRole("link", { name: "People" })).toHaveAttribute("aria-current", "page");
  await expect(drawer.getByRole("button", { name: "Close" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(menu).toBeFocused();
  await menu.click();
  await drawer.getByRole("link", { name: /^Elections/ }).click();
  await expect(page).toHaveURL(/\/elections$/);
  await expect(drawer).toBeHidden();
  expect(errors).toEqual([]);
});

test("the browser's bar takes the header's colour, and follows the light/dark toggle", async ({ page }) => {
  await page.goto("/");
  const bar = () => page.locator('meta[name="theme-color"]').first().getAttribute("content");
  const sheet = () =>
    page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--sheet").trim());
  expect(await bar()).toBe(await sheet());
  await page.locator(".scheme-toggle").click();
  expect(await bar()).toBe(await sheet());
});

test("on a phone every field is at least 16px, so iOS does not zoom when one is tapped", async ({ page }, info) => {
  test.skip(info.project.name !== "phone");
  for (const url of ["/people", "/sessions", "/search?q=x"]) {
    await page.goto(url);
    const sizes = await page.evaluate(() =>
      [...document.querySelectorAll("input:not([type=checkbox]):not([type=radio]), select, textarea")].map((e) =>
        parseFloat(getComputedStyle(e).fontSize),
      ),
    );
    expect(sizes.length).toBeGreaterThan(0);
    for (const s of sizes) expect(s).toBeGreaterThanOrEqual(16);
  }
});

test("caveats sit in a rail beside the answer on a wide screen, and a long note folds to two lines on a phone", async ({
  page,
}, info) => {
  await page.goto("/ballot-measures");
  const caveats = page.locator("ul.caveats").first();
  await expect(caveats).toBeVisible();
  const float = await caveats.evaluate((e) => getComputedStyle(e).float);
  if (info.project.name !== "phone") {
    expect(float).toBe("right");
    // the rail shows every note whole, so no "More" button is shown
    for (const b of await caveats.locator(".caveat-more").all()) await expect(b).toBeHidden();
    return;
  }
  expect(float).toBe("none");
  const more = caveats.locator(".caveat-more").first();
  await expect(more).toHaveAttribute("aria-expanded", "false");
  await more.click();
  await expect(more).toHaveAttribute("aria-expanded", "true");
  await expect(more).toContainText("Less");
});

test("People offers the newest roster, from the manifest's sessions with acts", async ({ page }) => {
  await page.goto("/people");
  await expect(page.getByText("Or start from the roster:")).toBeVisible();
});

test("a citation held only outside the years asked says where it is held, not a blank page", async ({ page }) => {
  const errors = watchErrors(page);
  await page.route(/\/api\/tool\/search\?/, (route) =>
    route.fulfill({
      json: {
        result: null,
        coverage: { read_as: "a citation of section 13-4517" },
        caveats: [
          {
            code: "snapshot_gap",
            text: "Section 13-4517 is held in compilations of 2003-2025, none within the years asked.",
          },
        ],
      },
    }),
  );
  await page.goto("/search?q=13-4517&to=1990");
  await expect(page.getByText("none within the years asked").first()).toBeVisible();
  expect(errors).toEqual([]);
});
