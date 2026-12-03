import { writeFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";

const grant = "disposable-stage-admin-grant";
const workspace = {
  id: "fixture-workspace",
  name: "Synthetic research workspace with a long display name",
  slug: "fixture",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

async function fixture(page: Page, authorized: boolean) {
  let active = false;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const hasGrant = request.headers()["x-mil-admin-grant"] === grant;
    if (!authorized) return route.fulfill({ status: 401, json: { detail: "Owner required" } });
    switch (path) {
      case "/api/v1/auth/me":
        return route.fulfill({ json: {
          id: "owner", display_name: "Owner fixture", email: "", email_verified: true, provider: "tailscale",
        } });
      case "/api/v1/auth/owner-admin":
        if (request.method() === "POST") {
          active = true;
          return route.fulfill({ json: { grant, expires_in: 600 } });
        }
        expect(hasGrant).toBe(true);
        active = false;
        return route.fulfill({ status: 204 });
      case "/api/v1/workspaces":
        return route.fulfill({ json: [{ ...workspace, role: active && hasGrant ? "owner" : "member" }] });
      case "/api/v1/research/candidates":
        return route.fulfill({ json: { items: [], total: 0 } });
      case "/api/v1/ideas":
        return route.fulfill({ json: [] });
      default:
        return route.fulfill({ json: { items: [], total: 0 } });
    }
  });
}

async function expectReflow(page: Page, viewport: number) {
  const size = await page.evaluate(() => {
    const { clientWidth, scrollWidth } = document.documentElement;
    const overflow = Array.from(document.querySelectorAll<HTMLElement>(
      ".topbar, .workspace-controls, .owner-admin-toggle, .page-heading",
    )).map((element) => [element.className, element.getBoundingClientRect().right]);
    return { clientWidth, scrollWidth, overflow };
  });
  expect(size.clientWidth).toBeLessThanOrEqual(viewport);
  expect(size.scrollWidth, JSON.stringify(size)).toBe(size.clientWidth);
}

test("recognizes the owner on a deep link and toggles admin mode by keyboard", async ({ page }) => {
  await fixture(page, true);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/research/candidates");
  await expect(page).toHaveURL(/\/research\/candidates$/);
  await expect(page.getByRole("heading", { name: "Research Candidates" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
  await expectReflow(page, 320);

  const admin = page.getByRole("button", { name: "Administrator mode" });
  await expect(admin).toHaveAttribute("aria-pressed", "false");
  await expect(admin).toHaveText("Administrator mode Off");
  await admin.focus();
  await page.keyboard.press("Space");
  await expect(admin).toHaveAttribute("aria-pressed", "true");
  await expect(admin).toHaveText("Administrator mode On");
  await expect(page.getByText("Simulation only · owner")).toBeVisible();
  await expect(admin).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(admin).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Simulation only · member")).toBeVisible();
  await admin.click();
  await expect(admin).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(admin).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("heading", { name: "Research Candidates" })).toBeVisible();
  const storage = await page.evaluate(() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage), document.cookie]);
  expect(storage.join()).not.toContain(grant);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  await expect(admin).toBeVisible();
  await expectReflow(page, 390);
});

test("denied owner sees a recoverable message without password fields or protected content", async ({ page }) => {
  await fixture(page, false);
  await page.goto("/research/candidates");
  await expect(page.getByRole("heading", { name: "Private workspace unavailable" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Research Candidates" })).toHaveCount(0);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
  await page.goto("/reset-password");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
});

test("scans the owner controls with axe when the local QA tool is supplied", async ({ page }, info) => {
  const axe = process.env.MIL_AXE_SCRIPT;
  test.skip(!axe, "A separately installed axe-core script is required");
  await fixture(page, true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/research/candidates");
  await expect(page.getByRole("button", { name: "Administrator mode" })).toBeVisible();
  await page.addScriptTag({ path: axe });
  async function scan() {
    return page.evaluate(async () => {
      const runner = (globalThis as unknown as { axe: { run(): Promise<unknown> } }).axe;
      return await runner.run() as { violations: unknown[] };
    });
  }
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const result = await scan();
    const report = info.outputPath(`axe-owner-${colorScheme}.json`);
    await writeFile(report, JSON.stringify(result, null, 2));
    await info.attach(`axe-owner-${colorScheme}.json`, { path: report, contentType: "application/json" });
    expect(result.violations).toEqual([]);
  }
});
