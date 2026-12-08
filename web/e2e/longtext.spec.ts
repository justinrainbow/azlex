// A text past the tool's page is read on, never left cut without a word.
import { expect, test } from "@playwright/test";

test("a statute cut at 60,000 characters says so and shows the whole text when asked", async ({ page }) => {
  await page.route(/\/api\/tool\/get_section\?/, async (route) => {
    const whole = /max_chars=2000000/.test(route.request().url());
    const res = await route.fetch();
    const env = await res.json();
    for (const v of env.result?.versions ?? []) v.body = `${"Long text. ".repeat(6000)}${whole ? "THE END." : ""}`;
    env.caveats = whole
      ? env.caveats
      : [...env.caveats, { code: "truncated", text: "Body cut at 60000 characters; raise max_chars for the rest." }];
    await route.fulfill({ json: env });
  });
  await page.goto("/ars/13-4517");
  // each version held (the synthetic section has two) says its own cut
  await expect(page.getByText("Only the first 60,000 characters of this text are shown.").first()).toBeVisible();
  await page.getByRole("button", { name: "Show the whole text" }).first().click();
  await expect(page.getByText("THE END.").first()).toBeVisible();
  await expect(page.getByText("Only the first 60,000 characters")).toHaveCount(0);
});

// a long act section, served as the tool serves it: a first part with the whole's length, the whole when asked
const WHOLE = Array.from(
  { length: 6 },
  (_, k) => `Part text ${k + 1}. ${"plain ".repeat(3000)}++an addition ${k + 1}++ `,
).join("");
async function longSection(page: import("@playwright/test").Page) {
  await page.route(/\/api\/tool\/get_act\?.*act_section=/, async (route) => {
    const whole = /max_chars=2000000/.test(route.request().url());
    await route.fulfill({
      json: {
        result: {
          units: [{ number: "1" }],
          text: whole ? WHOLE : WHOLE.slice(0, 40_000),
          text_total_chars: WHOLE.length,
        },
        coverage: {},
        caveats: [],
      },
    });
  });
}
const SEC = "/acts/56th-legislature-1st-regular-session/199";

test("a long section of an act is read a part at a time, the part in the address", async ({ page }) => {
  await longSection(page);
  await page.goto(SEC);
  await page.locator("ol.units button").first().click();
  await expect(page).toHaveURL(/[?&]sec=1\b/);
  const status = page.getByRole("status").filter({ hasText: /^Part 1 of \d+/ });
  await expect(status).toBeVisible();
  await page.getByRole("button", { name: "Next" }).first().click();
  await expect(page).toHaveURL(/[?&]part=2\b/);
  await expect(page.getByRole("status").filter({ hasText: /^Part 2 of/ })).toBeVisible();
  const second = await page.locator(".unit-text .ocr").innerText();
  await page.getByRole("button", { name: "Previous" }).first().click();
  await expect(page).not.toHaveURL(/[?&]part=/);
  // the same part opened cold, from a shared link, is the same text
  await page.goto(`${SEC}?sec=1&part=2`);
  await expect(page.locator(".unit-text .ocr")).toHaveText(second);
});

test("no act part opens inside an addition, and a part past the end says so", async ({ page }) => {
  await longSection(page);
  await page.goto(`${SEC}?sec=1&part=2`);
  // every part holds whole additions only: no part starts or ends inside "++…++"
  const ins = page.locator(".unit-text ins");
  await expect(ins.first()).toHaveText(/^an addition \d$/);
  await page.goto(`${SEC}?sec=1&part=99`);
  await expect(page.getByText(/there is no part 99/)).toBeVisible();
  await page.getByRole("button", { name: "Read its last part" }).click();
  await expect(page.getByRole("status").filter({ hasText: /^Part (\d+) of \1\b/ })).toBeVisible();
});

test("a statute shown whole keeps that in its address", async ({ page }) => {
  await page.route(/\/api\/tool\/get_section\?/, async (route) => {
    const whole = /max_chars=2000000/.test(route.request().url());
    const env = await (await route.fetch()).json();
    for (const v of env.result?.versions ?? []) v.body = `${"Long text. ".repeat(6000)}${whole ? "THE END." : ""}`;
    if (!whole)
      env.caveats = [
        ...env.caveats,
        { code: "truncated", text: "Body cut at 60000 characters; raise max_chars for the rest." },
      ];
    await route.fulfill({ json: env });
  });
  await page.goto("/ars/13-4517");
  await page.getByRole("button", { name: "Show the whole text" }).first().click();
  await expect(page).toHaveURL(/[?&]text=whole\b/);
  await page.reload();
  await expect(page.getByText("THE END.").first()).toBeVisible();
});

test("a part number that is not a whole number opens the first part", async ({ page }) => {
  await longSection(page);
  await page.goto(`${SEC}?sec=1&part=1.5`);
  await expect(page.getByRole("status").filter({ hasText: /^Part 1 of \d+/ })).toBeVisible();
});
