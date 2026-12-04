import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e-native",
  workers: 1,
  timeout: 60_000,
  reporter: "list",
  use: {
    baseURL: process.env.MIL_E2E_URL,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } }
      : { channel: "chrome" }),
    trace: "off",
    screenshot: "off",
    video: "off",
  },
});
