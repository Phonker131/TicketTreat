import {expect,test} from "@playwright/test";

test("Existing notification settings preserve independent opt-out",async({page})=>{
  await page.addInitScript(()=>localStorage.setItem("tickettreat_web_auth","browser-session"));
  await page.route("**/auth/me",route=>route.fulfill({json:{
    account:{id:12,first_name:"Alex",last_name:"Test",email:"alex@example.test",role:"participant"},
    guest:{first_name:"Alex",visits:2},email_verified:true
  }}));
  let prefs={email_enabled:true,telegram_enabled:true,new_events_enabled:true};
  await page.route("**/auth/broadcast-preferences",route=>{
    if(route.request().method()==="PUT")prefs=route.request().postDataJSON();
    return route.fulfill({json:prefs});
  });
  await page.goto("/profile?lang=en&tab=broadcasts");
  const alerts=page.getByRole("checkbox",{name:"New events in previous channel"});
  const telegram=page.getByRole("checkbox",{name:"Previous delivery channel"});
  await expect(alerts).toBeChecked();
  await expect(page.locator("#profile-panel-broadcasts")).not.toContainText(/Telegram/i);
  await alerts.uncheck();
  await page.getByRole("button",{name:"Save preferences"}).click();
  await expect(page.getByRole("status").filter({hasText:"Your preferences have been saved."})).toBeVisible();
  expect(prefs).toEqual({email_enabled:true,telegram_enabled:true,new_events_enabled:false});
  await page.reload();
  await expect(alerts).not.toBeChecked();
  await expect(telegram).toBeChecked();
  await telegram.uncheck();
  await expect(alerts).toBeDisabled();
});
