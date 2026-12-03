import {defineConfig,devices} from "@playwright/test";

export default defineConfig({
  testDir:"./e2e",
  timeout:30_000,
  expect:{timeout:15_000},
  retries:0,
  workers:1,
  reporter:"list",
  use:{
    baseURL:"http://127.0.0.1:3000",
    trace:"retain-on-failure",
    // Local Linux dev images often provide system Chromium instead of a
    // Playwright-managed download. CI continues using the pinned browser.
    ...(process.env.TICKETTREAT_E2E_CHROMIUM_PATH
      ? {launchOptions:{executablePath:process.env.TICKETTREAT_E2E_CHROMIUM_PATH}}
      : {}),
  },
  webServer:{command:"PORT=3000 npm run start -- -H 127.0.0.1",url:"http://127.0.0.1:3000",reuseExistingServer:process.env.TICKETTREAT_E2E_PRESTARTED_SERVER==="1"||!process.env.CI,timeout:120_000},
  projects:[{name:"chromium",use:{...devices["Desktop Chrome"],
    ...(process.env.TICKETTREAT_E2E_CHROMIUM_PATH ? {
      launchOptions:{executablePath:process.env.TICKETTREAT_E2E_CHROMIUM_PATH},
    } : {}),
  }}],
});
