import { defineConfig, devices } from "@playwright/test";

const webPort = 3100;
const apiPort = 8100;
const database =
  process.env.E2E_DATABASE_SERVER ?? "localhost:55432"; /* a throwaway PostgreSQL server */

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 45_000,
  fullyParallel: true,
  workers: process.env.CI ? 2 : 3,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${webPort}`,
    trace: "off",
    locale: "en-UG",
    actionTimeout: 10_000,
  },
  projects: [
    { name: "computer", use: { ...devices["Desktop Chrome"] }, testIgnore: /phone\.spec\.ts/ },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /phone\.spec\.ts/ },
  ],
  webServer: [
    {
      command: "sh ../scripts/run-e2e-api.sh",
      url: `http://localhost:${apiPort}/health/ready`,
      env: { E2E_DATABASE_SERVER: database, E2E_API_PORT: String(apiPort) },
      timeout: 60_000,
      reuseExistingServer: false,
    },
    {
      command: `npm run build && node scripts/start-standalone.mjs`,
      url: `http://localhost:${webPort}/login`,
      env: { INTERNAL_API_URL: `http://127.0.0.1:${apiPort}`, PORT: String(webPort) },
      timeout: 180_000,
      reuseExistingServer: false,
    },
  ],
});
