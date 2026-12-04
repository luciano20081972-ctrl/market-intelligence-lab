import { expect, test } from "@playwright/test";

const views = [
  { path: "/", heading: "Research dashboard", healthy: "System ready" },
  { path: "/status", heading: "System status", healthy: "API and database healthy" },
];

for (const { path, heading, healthy } of views) {
  test(`${heading} reports an invalid health response and recovers on retry`, async ({ page }) => {
    await page.route("**/health", route => route.fulfill({
      contentType: "text/html",
      body: "<!doctype html><html></html>",
    }));
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    const error = page.getByRole("alert").filter({ hasText: "Unable to load data" });
    await expect(error).toContainText("The server returned an invalid API response.");

    await page.unroute("**/health");
    await error.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByText(healthy, { exact: true })).toBeVisible();
    await expect(error).toHaveCount(0);
  });
}
