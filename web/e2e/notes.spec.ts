// A note shown by hover or focus can be dismissed with Escape (WCAG 1.4.13), and comes back on the next hover.
import { expect, test } from "@playwright/test";

test("Escape hides a note opened by focus or hover until it is left", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "hover is a desktop pointer's");
  await page.goto("/sessions");
  const btn = page.locator(".info-btn").first();
  const pop = page.locator(".info-pop").first();
  await btn.focus();
  await expect(pop).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pop).toBeHidden();
  // focus moves on, then a hover shows it again
  await page.keyboard.press("Tab");
  await btn.hover();
  await expect(pop).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pop).toBeHidden();
});

test("one Escape closes a note pinned by a click, though focus goes back to its button", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the note is pinned by a desktop click");
  await page.goto("/sessions");
  const btn = page.locator(".info-btn").first();
  const pop = page.locator(".info-pop").first();
  await btn.click();
  await expect(pop).toBeVisible();
  await page.mouse.move(0, 0);
  await page.keyboard.press("Escape");
  await expect(pop).toBeHidden();
  await expect(btn).toBeFocused();
});
