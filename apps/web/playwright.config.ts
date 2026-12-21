import { defineConfig } from "@playwright/test";

// End-to-end tests drive the real web app and API against a local Postgres
// database named minos_e2e, which app.e2e_setup empties before every run.
// Ports differ from `pnpm dev` and the API's default, so both can run at once.
const API_PORT = 8100;
const WEB_PORT = 3100;
const E2E_DATABASE_URL =
  process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://minos:minos@127.0.0.1:5433/minos_e2e";

export default defineConfig({
  testDir: "e2e",
  testMatch: "**/*.e2e.ts",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    viewport: { width: 1920, height: 1080 },
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `uv run python -m app.e2e_setup && uv run python -m uvicorn e2e_app:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: "../api",
      url: `http://127.0.0.1:${API_PORT}/health`,
      env: { DATABASE_URL: E2E_DATABASE_URL, GOOGLE_CLIENT_ID: "test-client", GOOGLE_CLIENT_SECRET: "test-secret", APP_ORIGIN: `http://127.0.0.1:${WEB_PORT}` },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      // Its own build folder, so it never clashes with `pnpm dev`.
      command: `npx next dev --port ${WEB_PORT}`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { API_URL: `http://127.0.0.1:${API_PORT}`, NEXT_DIST_DIR: ".next-e2e" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
