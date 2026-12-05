import {test,expect} from "@playwright/test";

const fixtures=[
  {id:901,title:"Archived concert fixture",starts_at:"2020-12-01T19:00:00",publication:{status:"published",visible:true}},
  {id:902,title:"Future social evening",starts_at:"2099-12-01T19:00:00+01:00",publication:{status:"published",visible:true}},
  {id:903,title:"Cancelled past fixture",starts_at:"2020-12-01T19:00:00",is_cancelled:true,publication:{status:"published",visible:false}},
  {id:904,title:"Draft without date",starts_at:null,publication:{status:"draft",visible:false}},
  {id:905,title:"Scheduled future fixture",starts_at:"2099-12-05T19:00:00",publication:{status:"scheduled",visible:false}},
].map(event=>({location:"Prague",city:"Prague",organizer:"CI",registered_count:1,max_participants:8,is_cancelled:false,owner_account_id:2,languages:["en","cs"],...event}));

async function mockDashboard(page:import("@playwright/test").Page,role:string,events:unknown[]=fixtures){
  await page.addInitScript(()=>localStorage.setItem("tickettreat_web_auth","browser-session"));
  await page.route("**/api/gateway/**",route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/manage/me"))return route.fulfill({json:{account_id:1,email:"admin@example.invalid",role,base_role:role}});
    if(path.endsWith("/manage/events"))return route.fulfill({json:events});
    return route.fulfill({status:404,json:{detail:"fixture_not_found"}});
  });
}

for(const locale of ["en","cs"] as const){
  test("global admins can show and hide dated past events "+locale,async({page})=>{
    const cs=locale==="cs";
    await page.setViewportSize({width:390,height:844});
    await mockDashboard(page,"global_admin");
    await page.goto("/admin?lang="+locale);
    const cards=page.locator(".tp-admin-card");
    await expect(cards).toHaveCount(3);
    await expect(cards.filter({hasText:"Future social evening"}).locator(".tp-status-name")).toHaveText(cs?"Zveřejněno":"Published");
    await expect(cards.filter({hasText:"Draft without date"})).toBeVisible();
    const toggle=page.getByRole("button",{name:cs?"Zobrazit proběhlé akce (2)":"Show past events (2)"});
    await expect(toggle).toHaveAttribute("aria-pressed","false");
    await toggle.click();
    await expect(cards).toHaveCount(5);
    await expect(cards.filter({hasText:"Archived concert fixture"}).locator(".tp-status-name")).toHaveText(cs?"Proběhlo":"Past event");
    await expect(cards.filter({hasText:"Cancelled past fixture"}).locator(".tp-status-name")).toHaveText(cs?"Zrušeno":"Cancelled");
    await page.getByLabel(cs?"Stav":"Status",{exact:true}).selectOption("past");
    await expect(cards).toHaveCount(1);
    await page.getByRole("button",{name:cs?"Skrýt proběhlé akce (2)":"Hide past events (2)"}).click();
    await expect(cards).toHaveCount(3);
    await expect(toggle).toHaveAttribute("aria-pressed","false");
    await page.reload();
    await expect(cards).toHaveCount(3);
  });
}

test("ordinary organizer keeps the existing event list",async({page})=>{
  await mockDashboard(page,"organizer");
  await page.goto("/admin?lang=en");
  await expect(page.locator(".tp-admin-card")).toHaveCount(5);
  await expect(page.getByRole("button",{name:/Show past events/})).toHaveCount(0);
  await expect(page.locator(".tp-admin-card").filter({hasText:"Archived concert fixture"}).locator(".tp-status-name")).toHaveText("Published");
});

test("archive-only dashboard offers a way to restore past events",async({page})=>{
  await mockDashboard(page,"global_admin",[fixtures[0]]);
  await page.goto("/admin?lang=en");
  await expect(page.getByText("No upcoming events. Show past events to view the archive.")).toBeVisible();
  await page.getByRole("button",{name:"Show past events (1)"}).click();
  await expect(page.locator(".tp-admin-card")).toHaveCount(1);
});
