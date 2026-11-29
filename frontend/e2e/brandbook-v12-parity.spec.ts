import {test,expect} from "@playwright/test";

test("brandbook: dark and light wordmarks follow the root theme", async ({page})=>{
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.addInitScript(()=>localStorage.setItem("tt4-theme","dark"));
  // The homepage hero intentionally hides navigation until the tear finishes;
  // use a normal public page to test the actual theme control and wordmarks.
  await page.goto("/privacy-policy?lang=en",{waitUntil:"domcontentloaded"});
  await expect(page.locator(".wordmark-logo-dark")).toBeVisible();
  await expect(page.locator(".wordmark-logo-light")).toBeHidden();
  // A server-rendered button becomes interactive only after hydration.
  await expect(page.locator(".topbar-menu-toggle")).toBeEnabled();
  await page.locator(".tt-theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  await expect(page.locator(".wordmark-logo-light")).toBeVisible();
  await expect(page.locator(".wordmark-logo-dark")).toBeHidden();
});

test("welcome tour: three guest-facing slides each show distinct content",async({page})=>{
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.goto("/?story&lang=en",{waitUntil:"domcontentloaded"});
  const story=page.getByRole("dialog",{name:/TicketTreat/});
  await expect(story).toBeVisible();
  const kickers=[/Find/,/Reserve/,/Arrive/];
  for(let step=0;step<3;step++){
    await expect(story.locator(".tp-tour-kicker")).toContainText(kickers[step]);
    await expect(story.locator(".tp-tour-phone")).toBeVisible();
    if(step<2)await story.getByRole("button",{name:/Next/}).click();
  }
  await expect(story.getByText(/Scan at the door, earn rewards/i)).toBeVisible();
  await story.getByRole("button",{name:/Explore events/}).click();
  await expect(story).toHaveCount(0);
});

test("brandbook: organizer directory shows a non-clickable example only while it is empty",async({page})=>{
  await page.goto("/organizers?nostory",{waitUntil:"domcontentloaded"});
  const real=await page.locator(".tt-organizer-directory-card").count();
  await expect(page.locator(".tt-organizer-ghost")).toHaveCount(real?0:1);
  await expect(page.locator(".tt-organizer-ghost a")).toHaveCount(0);
  if(!real)await expect(page.locator(".tt-organizer-ghost h2")).toBeVisible();
});

test("brandbook: all publicly referenced brand stamps exist",async({request})=>{
 for(const path of ["/brand/glyph-ticket.svg","/tickettreat-wordmark-dark.svg"]){
  const response=await request.get(path);
  expect(response.ok(),path).toBe(true);
  expect(await response.text()).toContain("<svg");
 }
});


test("official vector wordmarks match the brandbook with no font or blend dependencies",async({request,page})=>{
  for(const [path,letterColor] of [["/tickettreat-wordmark.svg","#02070A"],["/tickettreat-wordmark-dark.svg","#F0EBE1"]]){
    const res=await request.get(path);
    expect(res.ok(),path).toBeTruthy();
    const content=await res.text();
    expect(content).toContain("viewBox");
    expect(content).toContain(letterColor);
    expect(content).toContain("#FC734D");
    expect(content).toContain("#0297DE");
    expect(content).toContain("<path");
    expect(content).not.toMatch(/<text\b|mix-blend-mode|font-family/i);
  }
  for(const theme of ["light","dark"]){
    await page.addInitScript((t)=>localStorage.setItem("tt4-theme",t),theme);
    await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
    await expect(page.locator(".wordmark")).toHaveCSS("background-color","rgba(0, 0, 0, 0)");
    const shown=page.locator(theme==="dark"?".wordmark-logo-dark":".wordmark-logo-light");
    await expect(shown).toBeVisible();
    const size=await shown.evaluate(el=>{const r=el.getBoundingClientRect();return {width:r.width,height:r.height}});
    expect(size.width).toBeGreaterThan(100);
    expect(size.height).toBeGreaterThan(15);
  }
});
