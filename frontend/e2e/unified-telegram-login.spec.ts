import {expect,test} from "@playwright/test";

test("public profile hides Telegram sign-in even when the backend offers it",async({page})=>{
  await page.route("**/api/gateway/demo/auth/telegram/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:false})}));
  await page.route("**/api/gateway/demo/auth/telegram/browser/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:true})}));
  await page.goto("/profile?lang=en");
  await expect(page.getByRole("button",{name:"Continue with Telegram"})).toHaveCount(0);
  await expect(page.locator(".tt-auth-social-row button.tt-auth-provider-button")).toHaveCount(1);
});

test("pre-existing account linking remains available in profile",async({page})=>{
  await page.goto("/profile?lang=cs");
  // The site still exposes the email/password and Google login routes;
  // existing users are never forced into Telegram sign-in.
  await expect(page.locator("form input[type=email]").first()).toBeVisible();
  await expect(page.locator("form input[type=password]").first()).toBeVisible();
});

test("official Telegram OIDC failure does not restore a public Telegram button",async({page})=>{
  await page.route("**/api/gateway/demo/auth/telegram/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:true})}));
  await page.route("**/api/gateway/demo/auth/telegram/browser/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:true})}));
  await page.goto("/profile?lang=en&telegram=failed");
  await expect.poll(()=>new URL(page.url()).searchParams.has("telegram")).toBe(false);
  await expect(page.getByRole("button",{name:"Continue with Telegram"})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Sign in with the bot instead"})).toHaveCount(0);
  await expect(page.locator("form input[type=email]").first()).toBeVisible();
});

test("successful Telegram callback validates the new cookie and opens My tickets",async({page})=>{
  // A real email login is used only to seed the same HttpOnly session cookie
  // shape that the Telegram callback issues. Its bearer never enters JS.
  await page.goto("/profile?lang=en");
  await page.locator('form input[type="email"]').first().fill("browser-e2e@example.invalid");
  await page.locator('form input[type="password"]').first().fill("Browser-only-testing-passphrase-2026");
  await page.locator('form button[type="submit"]').first().click();
  await expect.poll(()=>page.evaluate(()=>localStorage.getItem("tickettreat_web_auth"))).toBe("browser-session");
  const cookie=(await page.context().cookies()).find(x=>x.name==="tt_web_session");
  expect(cookie?.httpOnly).toBe(true);
  // Telegram OIDC provides the cookie before this browser marker exists.
  await page.evaluate(()=>localStorage.removeItem("tickettreat_web_auth"));
  await page.goto("/profile?lang=en&telegram=success");
  await expect(page).toHaveURL(/\/tickets(?:\?.*)?$/);
  expect(new URL(page.url()).searchParams.has("telegram")).toBe(false);
  await expect(page.getByText("Telegram sign-in failed or expired. Please try again.")).toHaveCount(0);
  expect(await page.evaluate(()=>localStorage.getItem("tickettreat_web_auth"))).toBe("browser-session");
});

test("failed Telegram OIDC does not split public provider icons",async({page})=>{
  await page.route("**/api/gateway/demo/auth/telegram/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:true})}));
  await page.route("**/api/gateway/demo/auth/telegram/browser/status",route=>
    route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({enabled:true})}));
  await page.goto("/profile?lang=en&telegram=failed");
  const buttons=page.locator(".tt-auth-social-row button.tt-auth-provider-button");
  await expect(buttons).toHaveCount(1);
  await expect(buttons.first()).toHaveAttribute("aria-label","Continue with Google");
});

test("Telegram success marker without verified session is not reported as successful",async({page})=>{
  await page.goto("/profile?lang=en&telegram=success");
  await expect(page.getByText("We couldn't load your profile.",{exact:false})).toBeVisible();
  await expect(page.getByText("Telegram sign-in is complete.",{exact:true})).toHaveCount(0);
  await expect.poll(()=>new URL(page.url()).searchParams.has("telegram")).toBe(false);
});
