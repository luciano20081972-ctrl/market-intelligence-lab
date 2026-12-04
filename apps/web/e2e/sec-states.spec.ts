import { expect, test } from "@playwright/test";

test("SEC filings distinguish an unavailable response from an empty collection", async ({ page }) => {
  let fail = true;
  await page.route("**/api/v1/sec/filings", route => route.fulfill(fail
    ? { status: 503, json: { detail: "Filings are temporarily unavailable." } }
    : { json: { items: [], total: 0 } }));

  await page.goto("/sec");
  const error = page.getByRole("alert").filter({ hasText: "Filings are temporarily unavailable." });
  await expect(error).toBeVisible();
  await expect(page.getByText("No filings loaded", { exact: true })).toHaveCount(0);

  fail = false;
  await error.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("No filings loaded", { exact: true })).toBeVisible();
  await expect(error).toHaveCount(0);
});

test("SEC fixture import reports a rejected request without claiming success", async ({ page }) => {
  await page.route("**/api/v1/sec/imports", route => route.fulfill({
    status: 403,
    json: { detail: "Fixture import is restricted in this workspace." },
  }));
  await page.goto("/sec");
  await page.getByRole("button", { name: "Load deterministic fixture filings" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Fixture import is restricted in this workspace." }))
    .toBeVisible();
  await expect(page.getByText("Fixture filings loaded without network access.")).toHaveCount(0);
});
