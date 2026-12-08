// Browser smoke tests (e2e/): the built app on the synthetic index, at desktop and phone widths.
// `npm run build` first; `npm run e2e` runs them.
import { defineConfig, devices } from "@playwright/test";

const port = 5199;

export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  // the first tool call starts azlex-mcp (uv run), which can take several seconds
  expect: { timeout: 20_000 },
  reporter: process.env.CI ? "github" : "list",
  // a flaky step is retried once on CI, and a failure keeps a trace and a screenshot in test-results/ to read
  retries: process.env.CI ? 1 : 0,
  // a test that passes only on its retry fails the run on CI, so a flake is seen (and its trace uploaded)
  failOnFlakyTests: !!process.env.CI,
  use: { baseURL: `http://127.0.0.1:${port}`, trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Desktop Chrome"], viewport: { width: 320, height: 812 }, hasTouch: true } },
  ],
  webServer: {
    command: "tsx e2e/serve.ts",
    env: { PORT: String(port) },
    url: `http://127.0.0.1:${port}/api/build`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
