import { expect, test } from "@playwright/test";

test("keyboard and narrow-screen navigation expose all destinations", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Research dashboard" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();

  const navigation = page.getByRole("navigation", { name: "Primary navigation" });
  const disclosure = navigation.getByText("More & administration");
  await disclosure.focus();
  await page.keyboard.press("Enter");
  const search = navigation.getByRole("searchbox", { name: "Find a tool" });
  await page.keyboard.press("Tab");
  await expect(search).toBeFocused();
  await search.fill("system services");
  await expect(navigation.getByRole("link", { name: "System Services" })).toBeVisible();
  await expect(navigation.getByRole("link", { name: "Activity Log" })).toHaveCount(0);
  await search.fill("not a destination");
  await expect(navigation.getByRole("status")).toHaveText("No tools match your search.");
  await page.keyboard.press("Escape");
  await expect(disclosure).toBeFocused();
  await expect(search).toBeHidden();
  await expect(navigation.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  await expect(page.getByRole("combobox", { name: "Workspace" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("market filters survive a detail visit and browser history", async ({ page }) => {
  await page.goto("/assets");
  await page.getByRole("searchbox", { name: "Search assets" }).fill("AAPL");
  const results = page.getByRole("region", { name: "Asset results table" });
  await expect(page.getByRole("status")).toHaveText(/· 1 asset$/);
  const aapl = results.getByRole("row").filter({ has: page.getByRole("link", { name: "AAPL", exact: true }) });
  await expect(aapl.getByRole("cell", { name: /^Synthetic demonstration/ })).toBeVisible();
  await aapl.getByRole("link", { name: "AAPL", exact: true }).click();

  await expect(page.getByRole("heading", { name: "AAPL" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Source and freshness" })).toBeVisible();
  await expect(page.getByText("Synthetic demonstration", { exact: true })).toBeVisible();
  const rows = page.getByRole("region", { name: "Daily price and volume observations" }).getByRole("row");
  await page.getByRole("button", { name: "120 bars", exact: true }).click();
  await expect(page.getByRole("button", { name: "120 bars", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Show all 120 bars" }).click();
  await expect(rows).toHaveCount(121);
  await page.goBack();
  await expect(page.getByRole("searchbox", { name: "Search assets" })).toHaveValue("AAPL");
  await page.reload();
  await expect(page.getByRole("searchbox", { name: "Search assets" })).toHaveValue("AAPL");
  await page.goForward();
  await expect(page.getByRole("heading", { name: "AAPL" })).toBeVisible();
});

test("market results distinguish loading, network failure, retry and empty", async ({ page }) => {
  let failRequest = true;
  let releaseRequest: () => void = () => {};
  const requestGate = new Promise<void>(resolve => { releaseRequest = resolve; });
  await page.route("**/api/v1/assets?**", async route => {
    if (failRequest) {
      await requestGate;
      await route.abort("internetdisconnected");
    } else {
      await route.fulfill({ json: { items: [], pagination: { page: 1, page_size: 10, total: 0, pages: 0 } } });
    }
  });
  await page.goto("/assets");
  await expect(page.getByRole("status")).toContainText("Loading assets");
  releaseRequest();
  await expect(page.getByRole("alert")).toContainText("Unable to load data");
  failRequest = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("No matching assets")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("an unauthorized research deep link is rejected before protected content", async ({ page }) => {
  await page.route("**/api/v1/auth/me", route => route.fulfill({ status: 401, json: { detail: "Authentication required" } }));
  await page.goto("/research/candidates");
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Research Candidates" })).toHaveCount(0);
});

test("screening actions show fixture failure and the paper workspace stays simulation-only", async ({ page }) => {
  await page.route("**/api/v1/research/screening-runs", route => route.fulfill({ json: { items: [], total: 0 } }));
  await page.route("**/api/v1/research/screening-runs/reference-fixture", route => route.fulfill({ status: 503, json: { detail: "Fixture screen unavailable" } }));
  await page.goto("/research/funnel");
  await page.getByRole("button", { name: "Run reference screen" }).click();
  await expect(page.getByRole("alert")).toContainText("Fixture screen unavailable");
  await expect(page.getByText("No screening run")).toBeVisible();
  await page.goto("/paper-portfolios");
  await expect(page.getByText(/Simulation only/).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Paper portfolios", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /connect broker|submit live order/i })).toHaveCount(0);
});
