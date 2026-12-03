import {expect,test} from "@playwright/test";

for(const language of ["en","cs"] as const){
  test(`compact provider icons and email copy fit narrow screens (${language})`,async({page})=>{
    await page.setViewportSize({width:320,height:740});
    await page.route("**/api/gateway/demo/auth/google/status",route=>
      route.fulfill({contentType:"application/json",body:JSON.stringify({enabled:true})}));
    await page.route("**/api/gateway/demo/auth/facebook/status",route=>
      route.fulfill({contentType:"application/json",body:JSON.stringify({enabled:false})}));
    await page.route("**/api/gateway/demo/auth/telegram/status",route=>
      route.fulfill({contentType:"application/json",body:JSON.stringify({enabled:false})}));
    await page.route("**/api/gateway/demo/auth/telegram/browser/status",route=>
      route.fulfill({contentType:"application/json",body:JSON.stringify({enabled:true})}));
    await page.goto(`/profile?lang=${language}`);
    const row=page.locator(".tt-auth-social-row");
    await expect(row).toBeVisible();
    const icons=row.locator("button.tt-auth-provider-button");
    await expect(icons).toHaveCount(1);
    await expect(icons.nth(0)).toHaveAttribute("aria-label",
      language==="en"?"Continue with Google":"Pokračovat přes Google");
    await expect(page.getByRole("button",{name:/Telegram/i})).toHaveCount(0);
    expect(await icons.allTextContents()).toEqual([""]);
    await expect(row.locator("svg")).toHaveCount(1);
    await expect(page.locator(".tt-auth-method-divider")).toHaveText(
      language==="en"?"or with email":"nebo e-mailem");
    const form=page.locator("form.panel.form-stack").first();
    await expect(form.locator("input[type=email]")).toBeVisible();
    await expect(form.locator("input[type=password]")).toBeVisible();
    await expect(form.locator("h2")).toHaveText(language==="en"?"Sign in":"Přihlášení");
    for(const width of [320,375,390,768]){
      await page.setViewportSize({width,height:820});
      const measured=await icons.evaluateAll(buttons=>buttons.map(button=>{
        const b=button.getBoundingClientRect();
        return {left:b.left,right:b.right,width:b.width,height:b.height};
      }));
      expect(measured.every(b=>b.left>=0&&b.right<=width&&b.width>=50&&Math.abs(b.width-b.height)<=1))
        .toBe(true);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
    }
    await page.locator(".auth-tabs button").first().click();
    await expect(form.locator("h2")).toHaveText(language==="en"?"Create an account with email":"Registrace e-mailem");
    await expect(row.locator("button.tt-auth-provider-button")).toHaveCount(1);
    await expect(form.locator('input[type=email]')).toHaveCount(1);
  });
}

test("Facebook joins Google as a second public icon when enabled",async({page})=>{
  await page.setViewportSize({width:320,height:740});
  for(const service of ["google","telegram","telegram/browser","facebook"]){
    await page.route(`**/api/gateway/demo/auth/${service}/status`,route=>
      route.fulfill({contentType:"application/json",body:JSON.stringify({enabled:true})}));
  }
  await page.goto("/profile?lang=cs");
  const row=page.locator(".tt-auth-social-row");
  await expect(row.locator("button.tt-auth-provider-button")).toHaveCount(2);
  await expect(row.locator("button.tt-auth-provider-facebook")).toHaveAttribute("aria-label","Pokračovat přes Facebook");
  await expect(row.locator(".tt-facebook-beta-tag")).toHaveCount(0);
  await expect(row).not.toContainText(/V testování|In testing/i);
  await expect(row.locator("button.tt-auth-provider-facebook")).toBeEnabled();
  await expect(page.getByRole("button",{name:/Telegram/i})).toHaveCount(0);
  const positions=await row.locator("button.tt-auth-provider-button").evaluateAll(buttons=>buttons.map(button=>{
    const box=button.getBoundingClientRect();return {left:box.left,right:box.right,top:box.top};
  }));
  expect(positions.every(position=>position.left>=0&&position.right<=320)).toBe(true);
  expect(Math.max(...positions.map(p=>p.top))-Math.min(...positions.map(p=>p.top))).toBeLessThan(2);
  const rowBox=await row.boundingBox();
  expect(rowBox).not.toBeNull();
  expect(Math.abs((positions[0].left+positions[1].right)/2-(rowBox!.x+rowBox!.width/2))).toBeLessThan(3);
});


for(const language of ["en","cs"] as const){
  test(`Facebook connection status comes from the authenticated profile (${language})`,async({page})=>{
    const linkedText=language==="en"?"Facebook linked. You can sign in to the same TicketTreat account.":"Facebook je propojen. Můžete se přihlásit ke stejnému účtu TicketTreat.";
    const linkButton=language==="en"?"Link Facebook":"Propojit Facebook";
    let linked=true;
    await page.route("**/api/gateway/**/auth/me",route=>route.fulfill({
      contentType:"application/json",
      body:JSON.stringify({
        account:{id:123,email:"facebook-profile@example.test",first_name:"Test",last_name:"Profile",phone:null,instagram:null,contact_preference:"email",country_code:null,city:null,created_at:"2026-11-01T00:00:00Z",role:"participant"},
        guest:{id:123,access_token:"",telegram_id:12345,username:null,email:"facebook-profile@example.test",first_name:"Test",last_name:"Profile",visits:0},
        email_verified:true,facebook_linked:linked,
      })
    }));
    await page.route("**/api/gateway/demo/auth/facebook/status",route=>route.fulfill({
      contentType:"application/json",body:JSON.stringify({enabled:true})
    }));
    await page.goto(`/profile?lang=${language}`);
    const tab=page.locator("#profile-tab-connections");
    await tab.click();
    const panel=page.locator("#profile-panel-connections");
    await expect(panel.getByText(linkedText,{exact:false})).toBeVisible();
    await expect(panel).not.toContainText(/Telegram|TicketTreatBot/i);
    await expect(panel.getByRole("heading",{name:/Telegram/i})).toHaveCount(0);
    await expect(panel.getByRole("button",{name:linkButton,exact:true})).toHaveCount(0);
    await page.reload();
    await tab.click();
    await expect(panel.getByText(linkedText,{exact:false})).toBeVisible();
    linked=false;
    await page.goto(`/profile?lang=${language}&facebook=success`);
    await tab.click();
    await expect(panel.getByText(linkedText,{exact:false})).toHaveCount(0);
    await expect(panel.getByRole("button",{name:linkButton,exact:true})).toBeVisible();
  });
}
