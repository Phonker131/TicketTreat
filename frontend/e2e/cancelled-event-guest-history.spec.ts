import {test,expect} from "@playwright/test";

const id=991808;
const event={id,title:"Cancelled event history",organizer:"Test organizer",location:"Prague",
  country_code:"CZ",city:"Prague",description:"History",max_participants:20,registered_count:0,
  price:"0",currency:"CZK",languages:["en"],image_url:null,starts_at:"2026-11-30T18:00:00",
  is_cancelled:true,cancellation_reason:"Test cancellation",publication:{status:"published",visible:true,publish_at:null},
  visibility:"public",owner_account_id:1};
const tickets=["Alice","Bob"].map((first_name,i)=>({id:i+1,event_id:id,guest_id:i+1,
  ticket_status:"cancelled",payment_status:"not_required",payment_provider:"free",code:"TT-TEST"+i,
  checked_in_at:null,cancelled_at:"2026-11-28T10:00:00Z",
  guest:{id:i+1,first_name,last_name:"Example",email:first_name.toLowerCase()+"@example.invalid"}}));

test("cancelled event keeps guest history visible and read-only",async({page})=>{
  await page.addInitScript(()=>localStorage.setItem("tickettreat_web_auth","browser-session"));
  await page.route("**/api/gateway/api/v1/manage/**",route=>{
    const path=new URL(route.request().url()).pathname;
    const body=path.endsWith("/manage/me")?{account_id:1,email:"organizer@example.invalid",role:"organizer"}:
      path.endsWith("/participants")?{event,tickets,waitlist:[]}:
      path.endsWith("/manage/events/"+id)?event:null;
    return route.fulfill({status:body?200:404,contentType:"application/json",
      body:JSON.stringify(body??{detail:"not_available_in_fixture"})});
  });
  await page.goto("/admin/events/"+id+"?lang=en#guests");
  await expect(page.getByRole("heading",{name:"Registration history"})).toBeVisible();
  await expect(page.locator(".participant-list .participant-row")).toHaveCount(2);
  await expect(page.getByText("Alice Example")).toBeVisible();
  await expect(page.getByText("Bob Example")).toBeVisible();
  await expect(page.locator(".tp-tabs .tp-badge")).toHaveText("2");
  await expect(page.locator(".tt-printed-code-form")).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Remove from event"})).toHaveCount(0);
  await expect(page.locator(".participant-list .status-danger")).toHaveCount(2);
});
