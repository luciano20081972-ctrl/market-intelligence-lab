import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e-owner",
  timeout: 45_000,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5189",
    trace: "retain-on-failure",
    launchOptions: process.env.MIL_CHROMIUM_PATH
      ? { executablePath: process.env.MIL_CHROMIUM_PATH }
      : {},
  },
  webServer: {
    command: "pnpm exec vite --host 127.0.0.1 --port 5189 --strictPort",
    env: { VITE_API_BASE_URL: "", VITE_AUTH_MODE: "tailnet-owner" },
    url: "http://127.0.0.1:5189",
    reuseExistingServer: false,
  },
});
