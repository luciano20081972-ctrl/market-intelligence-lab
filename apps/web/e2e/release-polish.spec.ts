import { expect, test } from "@playwright/test";

test("operations reports are keyboard reachable on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 844 });
  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Operations Center" })).toBeVisible();
  const schedules = page.getByRole("region", { name: "Operational schedules" });
  await expect(schedules.getByRole("table", { name: "Operational schedules" })).toBeVisible();
  await schedules.focus();
  await expect(schedules).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => schedules.evaluate(element => element.scrollLeft)).toBeGreaterThan(0);
});

test("failed schedule fetch is distinct from an empty response and can retry", async ({ page }) => {
  let failed = true;
  await page.route("**/api/v1/operations/scheduled-tasks", route => failed
    ? route.fulfill({ status: 503, json: { detail: "Fixture schedules unavailable" } })
    : route.fulfill({ json: [] }));
  await page.goto("/operations");
  await expect(page.getByRole("alert")).toContainText("Fixture schedules unavailable");
  await expect(page.getByText("No private-beta schedules")).toHaveCount(0);
  failed = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("No private-beta schedules")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("source provenance remains discoverable at 200 percent text size", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/data-sources");
  await expect(page.getByRole("heading", { name: "Data sources" })).toBeVisible();
  await expect(page.getByText("Synthetic demonstration", { exact: true })).toBeVisible();
  await expect(page.locator("time").first()).toContainText("UTC");
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await page.getByRole("navigation", { name: "Primary navigation" }).getByText("More & administration").focus();
  await page.keyboard.press("Enter");
  const finder = page.getByRole("searchbox", { name: "Find a tool" });
  await finder.fill("Data History & Provenance");
  await page.getByRole("link", { name: "Data History & Provenance" }).click();
  await expect(page.getByRole("heading", { name: "Data manifests" })).toBeVisible();
});
