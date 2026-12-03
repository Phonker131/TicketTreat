import {test,expect} from "@playwright/test";

test("public sign-in does not promote Telegram while email access remains",async({page})=>{
  await page.goto("/profile?lang=en");
  await expect(page.getByRole("button",{name:"Continue with Telegram"})).toHaveCount(0);
  await expect(page.locator('form input[type="email"]').first()).toBeVisible();
  await expect(page.locator('form input[type="password"]').first()).toBeVisible();
});

test("Telegram callback without matching browser verifier cannot log in",async({request})=>{
  const response=await request.get(
    "/api/auth/telegram/callback?code=synthetic-code&state=synthetic-state",
    {maxRedirects:0});
  expect(response.status()).toBe(303);
  expect(response.headers()["location"]).toContain("telegram=failed");
  expect(response.headers()["set-cookie"]||"").not.toMatch(/tt_web_session=[^;]/);
});
