import {test,expect} from "@playwright/test";

const id=991809;
const event={id,title:"Cancellation dialog test",organizer:"Test organizer",location:"Prague",
  country_code:"CZ",city:"Prague",description:"Theme fixture",max_participants:20,registered_count:0,
  price:"0",currency:"CZK",languages:["en"],image_url:null,starts_at:"2027-01-30T18:00:00",
  is_cancelled:false,publication:{status:"published",visible:true,publish_at:null},
  visibility:"public",owner_account_id:1};

for(const theme of ["dark","light"] as const){
  test(`event cancellation modal has readable colors in ${theme} on mobile`,async({page})=>{
    await page.setViewportSize({width:390,height:700});
    await page.addInitScript(t=>{
      localStorage.setItem("tickettreat_web_auth","browser-session");
      localStorage.setItem("tt4-theme",t);
    },theme);
    let cancelCalls=0;
    await page.route("**/api/gateway/api/v1/manage/**",route=>{
      const path=new URL(route.request().url()).pathname;
      if(path.endsWith("/cancel"))cancelCalls++;
      const body=path.endsWith("/manage/me")?{account_id:1,email:"organizer@example.invalid",role:"organizer"}:
        path.endsWith("/participants")?{event,tickets:[],waitlist:[]}:
        path.endsWith("/manage/events/"+id)?event:null;
      return route.fulfill({status:body?200:404,contentType:"application/json",
        body:JSON.stringify(body??{detail:"not_available_in_fixture"})});
    });
    await page.goto("/admin/events/"+id+"?lang=en");
    await expect(page.locator("html")).toHaveAttribute("data-theme",theme);
    await page.locator(".tt-admin-event-toolbar").getByRole("button",{name:/cancel event/i}).click();
    const modal=page.locator(".tt-event-cancel-dialog");
    await expect(modal).toBeVisible();
    await modal.locator("textarea").fill("Unfortunately, the event has been cancelled.");
    const result=await modal.evaluate(el=>{
      const rgb=(s:string)=>{const a=s.match(/[\d.]+/g);if(!a||a.length<3)throw Error("Unexpected color "+s);return a.slice(0,3).map(Number)};
      const lum=(s:string)=>rgb(s).reduce((sum,c,i)=>{const v=c/255;return sum+(v<=.04045?v/12.92:((v+.055)/1.055)**2.4)*[.2126,.7152,.0722][i]},0);
      const contrast=(a:string,b:string)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
      const style=getComputedStyle(el),bg=style.backgroundColor;
      const close=getComputedStyle(el.querySelector(".button-outline")!);
      const textarea=getComputedStyle(el.querySelector("textarea")!);
      const hint=getComputedStyle(el.querySelector(".tt-cancel-required")!);
      const counter=getComputedStyle(el.querySelector(".tt-cancel-counter")!);
      const r=el.getBoundingClientRect();
      return {surfaceLuminance:lum(bg),text:contrast(style.color,bg),
        close:contrast(close.color,bg),input:contrast(textarea.color,textarea.backgroundColor),
        hint:contrast(hint.color,bg),counter:contrast(counter.color,bg),
        within:r.left>=0&&r.right<=window.innerWidth&&r.top>=0&&r.bottom<=window.innerHeight+1};
    });
    if(theme==="dark")expect(result.surfaceLuminance).toBeLessThan(.2);
    else expect(result.surfaceLuminance).toBeGreaterThan(.7);
    for(const ratio of [result.text,result.close,result.input,result.hint,result.counter])
      expect(ratio).toBeGreaterThanOrEqual(4.5);
    expect(result.within).toBe(true);
    await modal.getByRole("button",{name:"Close",exact:true}).click();
    await expect(modal).not.toBeVisible();
    expect(cancelCalls).toBe(0);
  });
}
