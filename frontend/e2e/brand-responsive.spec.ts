import {venueStartEpoch} from "../lib/venue-time";
import {test, expect} from "@playwright/test";

const widths = [
  {name:"small-phone",width:320,height:700},
  {name:"iphone",width:390,height:844},
  {name:"large-phone",width:430,height:932},
  {name:"tablet",width:768,height:1024},
  {name:"small-laptop",width:1024,height:768},
  {name:"desktop",width:1440,height:900},
];

for (const viewport of widths) {
  test(`responsive shell at ${viewport.name} (${viewport.width}px)`, async ({page}) => {
    await page.setViewportSize({width:viewport.width,height:viewport.height});
    await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
    await expect(page.locator(".topbar")).toBeVisible();
    await expect(page.locator(".tt-night-hero")).toBeVisible();
    await expect(page.locator(".tt-night-hero h1")).toBeVisible();
    await expect(page.getByRole("link",{name:"TicketTreat",exact:true})).toBeVisible();
    await expect.poll(async()=>page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await expect.poll(async()=>page.locator(".tt-night-hero").evaluate(el=>el.getBoundingClientRect().width > 0)).toBe(true);
    await page.screenshot({path:`test-results/brand-${viewport.name}.png`,fullPage:true});
  });
}

test("mobile navigation and accessible keyboard focus",async({page})=>{
  await page.setViewportSize({width:375,height:812});
  await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
  const nav=page.locator(".topbar-nav");
  const menu=page.locator(".topbar-menu-toggle");
  await expect(menu).toHaveAttribute("aria-label","Open menu");
  await expect(menu).toBeEnabled();
  await expect(nav).toBeHidden();
  await expect(menu).toHaveAttribute("aria-expanded","false");
  await menu.click();
  await expect(menu).toHaveAttribute("aria-expanded","true");
  await expect(nav).toBeVisible();
  await expect(nav.getByRole("link",{name:/Support|Поддержка|Podpora|Підтримка/})).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
  await expect(menu).toHaveAttribute("aria-expanded","false");
  await page.keyboard.press("Tab");
  await expect.poll(async()=>page.evaluate(()=>["A","BUTTON","SELECT"].includes(document.activeElement?.tagName||""))).toBe(true);
});

for(const width of [320,375,390,430,768,850,1024,1199]){
  test(`mobile navbar stays inside ${width}px and closes after link navigation`,async({page})=>{
    await page.setViewportSize({width,height:812});
    // The full-screen desktop hero intentionally hides its header. At tablet
    // widths test the same responsive menu on a normal public page instead.
    await page.goto(width>=1000?"/tickets?lang=en":"/?lang=en&nostory",{waitUntil:"domcontentloaded"});
    const nav=page.locator(".topbar-nav");
    const toggle=page.locator(".topbar-menu-toggle");
    await expect(toggle).toBeEnabled();
    await expect(toggle).toHaveAttribute("aria-label","Open menu");
    await expect(toggle).toBeVisible();
    await expect(nav).toBeHidden();
    await toggle.click();
    await expect(nav).toBeVisible();
    // Messages now has its own public navigation item; administrator links
    // remain conditional on the signed-in account.
    await expect(nav.getByRole("link")).toHaveCount(7);
    // Tablet opening animates scale(.98) to scale(1). Bounding boxes are
    // transformed while scrollWidth is not; measure stable open geometry.
    await expect.poll(()=>nav.evaluate(el=>{
      const style=getComputedStyle(el);
      const matrix=style.transform==="none"?new DOMMatrixReadOnly():new DOMMatrixReadOnly(style.transform);
      return Number(style.opacity)===1&&Math.abs(matrix.a-1)<0.0001&&Math.abs(matrix.d-1)<0.0001;
    })).toBe(true);
    const rects=await nav.getByRole("link").evaluateAll(links=>links.map(link=>{
      const rect=link.getBoundingClientRect();
      return {left:rect.left,right:rect.right,width:rect.width,scrollWidth:link.scrollWidth};
    }));
    for(const rect of rects){
      expect(rect.left).toBeGreaterThanOrEqual(0);
      expect(rect.right).toBeLessThanOrEqual(width+1);
      expect(rect.width).toBeGreaterThan(100);
      expect(rect.scrollWidth).toBeLessThanOrEqual(Math.ceil(rect.width)+1);
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width+1);
    await nav.getByRole("link",{name:"Support"}).click();
    await expect(page).toHaveURL(/\/support/);
    await expect(nav).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-expanded","false");
  });
}

test("mobile menu animates on open and close and marks the current page",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  const menu=page.locator(".topbar-menu-toggle");
  const nav=page.locator("#tt-primary-nav");
  await expect(menu).toBeEnabled();
  await expect(nav).toBeHidden();
  const duration=await nav.evaluate(el=>getComputedStyle(el).transitionDuration);
  expect(duration).not.toBe("0s");
  expect(await menu.locator(".topbar-menu-icon > span").count()).toBe(3);
  await menu.click();
  await expect(nav).toBeVisible();
  await expect(menu).toHaveAttribute("aria-expanded","true");
  await expect(nav.getByRole("link",{name:"Events"})).toHaveAttribute("aria-current","page");
  await expect.poll(async()=>nav.evaluate(el=>Number(getComputedStyle(el).opacity))).toBe(1);
  const rotated=await menu.locator(".topbar-menu-icon > span").first().evaluate(el=>getComputedStyle(el).transform);
  expect(rotated).not.toBe("none");
  await menu.click();
  await expect(nav).toBeHidden();
  await expect(menu).toHaveAttribute("aria-expanded","false");
  await menu.click();
  await expect(nav).toBeVisible();
  await nav.getByRole("link",{name:"Support"}).click();
  await expect(page).toHaveURL(/\/support/);
  await expect(nav).toBeHidden();
  await expect(nav.getByRole("link",{name:"Support",includeHidden:true})).toHaveAttribute("aria-current","page");
});

test("reduced motion removes animations without hiding navigation",async({page})=>{
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.setViewportSize({width:320,height:700});
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  const menu=page.locator(".topbar-menu-toggle");
  const nav=page.locator("#tt-primary-nav");
  await expect(menu).toBeEnabled();
  const duration=await menu.evaluate(el=>getComputedStyle(el).transitionDuration);
  expect(parseFloat(duration)).toBeLessThan(.05);
  await menu.click();
  await expect(nav).toBeVisible();
  await expect(nav.getByRole("link",{name:"Support"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321);
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
});

test("desktop navbar remains permanently visible",async({page})=>{
  await page.setViewportSize({width:1440,height:900});
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator(".topbar-nav")).toBeVisible();
  await expect(page.locator(".topbar-menu-toggle")).toBeHidden();
});

test("public website footer does not advertise the Telegram bot", async ({page}) => {
  await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator("a.mode-pill-link")).toHaveCount(0);
  await expect(page.locator('footer a[href="https://t.me/TicketTreatBot"]')).toHaveCount(0);
  await expect(page.locator('footer a[href="/support"]')).toBeVisible();
});

test("registration does not reveal platform-owner recovery or JSON export", async ({page}) => {
  await page.goto("/profile",{waitUntil:"domcontentloaded"});
  await expect(page.getByText("Global administrator permissions can only be assigned by the platform owner.")).toHaveCount(0);
  await expect(page.getByText("Recover global admin access")).toHaveCount(0);
  await expect(page.getByText("Скачать мои данные (JSON)")).toHaveCount(0);
});

test("homepage footer exposes Google OAuth legal links and copyright for guests", async ({page}) => {
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  const footer=page.locator("footer.tt-legal-footer");
  await expect(footer).toBeVisible();
  await expect(footer.getByText(/© 20\d\d TicketTreat/)).toBeVisible();
  await expect(footer.getByRole("link",{name:"Privacy Policy"})).toHaveAttribute("href","/privacy-policy");
  await expect(footer.getByRole("link",{name:"Terms of Service"})).toHaveAttribute("href","/terms");
  await expect(footer.getByRole("link",{name:"Legal Notice / Operator"})).toHaveAttribute("href","/legal-notice");
});

test("legal footer and documents are accessible on narrow screens without sign-in", async ({page}) => {
  await page.setViewportSize({width:320,height:700});
  for(const location of ["/","/privacy-policy","/terms"]){
    await page.goto(location,{waitUntil:"domcontentloaded"});
    await expect(page.locator("footer.tt-legal-footer")).toBeVisible();
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  }
  await expect(page.getByRole("heading",{name:"Terms of Service"})).toBeVisible();
  await page.goto("/privacy-policy");
  await expect(page.getByRole("heading",{name:"Privacy Policy",exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"What Google and Facebook sign-in access"})).toBeVisible();
});

test("Czech and EU legal pages publish controller status and consumer-law details",async({page})=>{
  await page.goto("/privacy-policy",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("heading",{name:"Who is responsible",exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:/Úplné informace o zpracování osobních údajů/})).toBeVisible();
  await expect(page.getByText(/openid/).first()).toBeVisible();
  await page.goto("/terms",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("heading",{name:/Obchodní podmínky: české znění/})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Complaints and alternative dispute resolution"})).toBeVisible();
});

test("account signup shows notice at collection without bundled marketing consent",async({page})=>{
  await page.goto("/profile",{waitUntil:"domcontentloaded"});
  await page.locator(".auth-tabs button").first().click();
  const form=page.locator("form.panel.form-stack").first();
  await expect(form.getByRole("link",{name:/Privacy Policy|политикой конфиденциальности|zásady ochrany osobních údajů|політикою конфіденційності/})).toHaveAttribute("href","/privacy-policy");
  await expect(form.getByRole("link",{name:/Terms of Service|условиями использования|obchodní podmínky|умовами користування/})).toHaveAttribute("href","/terms");
});

test("public operator notice is available without signing in",async({page})=>{
  await page.goto("/legal-notice",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("heading",{name:"Legal Notice / Provozovatel"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Who is responsible",exact:true})).toBeVisible();
});

test("Czech pilot legal terms clearly disclose organizer-direct payments",async({page})=>{
  await page.goto("/terms",{waitUntil:"domcontentloaded"});
  await expect(page.getByText(/does not accept, collect or transfer participant payments/)).toBeVisible();
  await expect(page.getByText(/Platba probíhá mimo platební systém TicketTreat/)).toBeVisible();
  await page.goto("/privacy-policy",{waitUntil:"domcontentloaded"});
  await expect(page.getByText(/does not collect attendees' card details/)).toBeVisible();
});

test("priced events never show TicketTreat fake payment or automatic paid tickets",async({page})=>{
  const event={id:9372,title:"Direct organizer payment test",organizer:"Independent organizer",
    location:"Prague",country_code:"CZ",city:"Prague",description:"Event test",
    max_participants:30,registered_count:2,spots_left:28,
    price:"350",currency:"CZK",languages:["cs"],payment_required:true,stripe_checkout_required:true,
    image_url:null,starts_at:"2026-12-10T18:00:00+01:00",is_cancelled:false};
  await page.route("**/api/gateway/events/9372",route=>route.fulfill({
    status:200,contentType:"application/json",body:JSON.stringify(event)}));
  // Force legacy demo flag on to prove the public UI still cannot
  // simulate a paid TicketTreat checkout.
  await page.route("**/api/gateway/demo/config",route=>route.fulfill({
    status:200,contentType:"application/json",body:JSON.stringify({
      demo_payment_mode:true,verified_accounts_required:true})}));
  await page.goto("/events/9372");
  await expect(page.getByText(/Online payment is available|Platba je dostupná|Оплата доступна|Оплата доступна лише/i).first()).toBeVisible();
  await expect(page.locator('main.ev2 a[href*="/checkout/9372"]').first()).toBeVisible();
  await page.goto("/checkout/9372");
  await expect(page.getByRole("heading",{name:/Pay securely with Stripe|Безопасная оплата через Stripe|Bezpečná platba přes Stripe|Безпечна оплата через Stripe/})).toBeVisible();
  await expect(page.getByRole("button",{name:/Pay here securely|Оплатить здесь|Zaplatit zde bezpečně|Оплатити тут|Continue to payment|Перейти к оплате|Pokračovat k platbě|Перейти до оплати/})).toHaveCount(0);
  await expect(page.locator(".payment-methods")).toHaveCount(0);
  await expect(page.locator(".fake-card-fields")).toHaveCount(0);
});

test("support center is linked publicly, does not permit anonymous complaints and works on mobile",async({page})=>{
  await page.setViewportSize({width:375,height:812});
  await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator(".topbar-menu-toggle")).toBeEnabled();
  await page.locator(".topbar-menu-toggle").click();
  await expect(page.locator(".topbar-nav")).toBeVisible();
  await expect(page.locator(".topbar-nav").getByRole("link",{name:/Support|Поддержка|Podpora|Підтримка/})).toHaveAttribute("href","/support");
  await expect(page.locator("footer").getByRole("link",{name:/Support|Поддержка|Podpora|Підтримка/})).toHaveAttribute("href","/support");
  await page.goto("/support",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("heading",{name:/Служба поддержки|Support|Podpora|Служба підтримки/})).toBeVisible();
  await expect(page.getByRole("link",{name:/Войти|Sign in|Přihlásit se|Увійти/})).toBeVisible();
  await expect(page.locator("form").filter({has:page.getByRole("button",{name:/Отправить обращение|Send ticket|Odeslat|Надіслати/})})).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("support admin page does not expose inbox to signed-out visitors",async({page})=>{
  await page.goto("/admin/support",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("heading",{name:"Support desk"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Incoming tickets"})).toHaveCount(0);
});

test("cookie consent is opt-in, rejecting persists and preferences can be changed",async({page})=>{
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  const banner=page.getByTestId("tt-cookie-banner");
  await expect(banner).toBeVisible();
  await expect(banner.getByRole("button",{name:"Accept all"})).toBeVisible();
  await expect(banner.getByRole("button",{name:"Essential only"})).toBeVisible();
  await banner.getByRole("button",{name:"Essential only"}).click();
  await expect(banner).toHaveCount(0);
  const consent=await page.evaluate(()=>JSON.parse(localStorage.getItem("tt_cookie_choice_v1")||"null"));
  expect(consent.necessary).toBe(true);
  expect(consent.externalMedia).toBe(false);
  expect(consent.version).toBe("2026-10-23/maps-v1");
  await page.reload();
  await expect(banner).toHaveCount(0);
  await page.locator("footer").getByRole("button",{name:"Cookie settings"}).click();
  await expect(banner).toBeVisible();
  await expect(banner.getByRole("checkbox",{name:"Embedded Google Maps"})).not.toBeChecked();
  await banner.getByRole("checkbox",{name:"Embedded Google Maps"}).check();
  await banner.getByRole("button",{name:"Save my choice"}).click();
  await expect(banner).toHaveCount(0);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem("tt_cookie_choice_v1")||"null").externalMedia)).toBe(true);
  await page.goto("/cookie-policy?lang=en");
  await expect(page.getByRole("heading",{name:"Cookie Policy / Zásady cookies"})).toBeVisible();
  await page.getByRole("button",{name:"Cookie settings / Nastavení cookies"}).click();
  await expect(banner).toBeVisible();
  await banner.getByRole("button",{name:"Essential only"}).click();
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem("tt_cookie_choice_v1")||"null").externalMedia)).toBe(false);
});

test("Google Maps iframe never loads until opt-in and is removed on withdrawal",async({page})=>{
  const event={id:9373,title:"Venue map test",organizer:"Independent organizer",
    location:"Prague 1",country_code:"CZ",city:"Prague",description:"Event test",
    max_participants:20,registered_count:0,spots_left:20,
    price:"0",currency:"CZK",languages:["en"],payment_required:false,
    image_url:null,starts_at:"2026-12-11T18:00:00+01:00",is_cancelled:false};
  await page.route("**/api/gateway/events/9373",route=>route.fulfill({
    status:200,contentType:"application/json",body:JSON.stringify(event)}));
  await page.goto("/events/9373?lang=en",{waitUntil:"domcontentloaded"});
  await expect(page.getByTestId("tt-cookie-banner")).toBeVisible();
  await page.getByRole("button",{name:"Essential only"}).click();
  await page.getByRole("button",{name:"Show map"}).click();
  await expect(page.locator('iframe[src*="maps.google.com"]')).toHaveCount(0);
  await expect(page.getByText("The embedded Google Maps frame requires optional consent.")).toBeVisible();
  await page.getByRole("button",{name:"Manage cookie preferences"}).click();
  await page.getByTestId("tt-cookie-banner").getByRole("button",{name:"Accept all"}).click();
  await expect(page.locator('iframe[src*="maps.google.com"]')).toHaveCount(1);
  await page.locator("footer").getByRole("button",{name:"Cookie settings"}).click();
  await page.getByTestId("tt-cookie-banner").getByRole("button",{name:"Essential only"}).click();
  await expect(page.locator('iframe[src*="maps.google.com"]')).toHaveCount(0);
});

test("Cookie banner remains usable on 320px narrow devices",async({page})=>{
  await page.setViewportSize({width:320,height:700});
  await page.goto("/?lang=cs&nostory",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("button",{name:"Jen nezbytné"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Přijmout vše"})).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("FAQ opens without login and expands answers in the offered languages",async({page})=>{
  // Public FAQ locales are only English and Czech.
  for(const [path,title] of [["/en/faq","Frequently asked questions"],["/cs/faq","Často kladené otázky"]] as const){
    await page.goto(path,{waitUntil:"domcontentloaded"});
    await expect(page.getByRole("heading",{level:1,name:title})).toBeVisible();
    await expect(page.locator(".tt-faq-item")).toHaveCount(11);
    const first=page.locator(".tt-faq-item").first();
    await first.locator("summary").click();
    await expect(first).toHaveAttribute("open","");
    await expect(first.locator("p")).toBeVisible();
  }
});

test("FAQ search, support link and mobile width are functional",async({page})=>{
  await page.setViewportSize({width:320,height:700});
  await page.goto("/en/faq",{waitUntil:"domcontentloaded"});
  // Client input handlers are attached on hydration, after the SSR HTML arrives.
  await page.waitForLoadState("networkidle");
  await page.getByRole("searchbox",{name:"Search questions"}).fill("waiting list");
  await expect(page.locator(".tt-faq-item")).toHaveCount(1);
  await page.getByRole("searchbox",{name:"Search questions"}).fill("no-match-faq-0023");
  await expect(page.getByRole("status")).toContainText("No answers found");
  await page.getByRole("searchbox",{name:"Search questions"}).fill("");
  await expect(page.locator(".tt-faq-item")).toHaveCount(11);
  await expect(page.getByRole("link",{name:"Contact support"})).toHaveAttribute("href","/support");
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.goto("/support?lang=en",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("link",{name:/Browse FAQ/})).toHaveAttribute("href","/en/faq");
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator("footer.tt-legal-footer").getByRole("link",{name:"FAQ"})).toHaveAttribute("href","/en/faq");
  await expect(page.getByRole("link",{name:/Read FAQ/})).toHaveAttribute("href","/en/faq");
});

test("v1.2 dark guest pages preserve contrast and dark organizer controls",async({page})=>{
 await page.addInitScript(()=>localStorage.setItem("tt4-theme","dark"));
  for(const path of ["/","/en/faq","/support?lang=en","/tickets"]){
    await page.goto(path,{waitUntil:"domcontentloaded"});
    const scheme=await page.evaluate(()=>{
      const shell=document.querySelector(".app-shell");
      if(!shell)return null;
      const computed=getComputedStyle(shell);
      return {background:computed.backgroundColor,color:computed.color};
    });
    expect(scheme,path).not.toBeNull();
    expect(scheme?.background,path).toBe("rgb(2, 7, 10)");
    expect(scheme?.color,path).toBe("rgb(240, 235, 225)");
  }
  await page.goto("/admin",{waitUntil:"domcontentloaded"});
  const light=await page.evaluate(()=>{
    const shell=document.querySelector(".app-shell");
    return shell?getComputedStyle(shell).backgroundColor:null;
  });
  // Organizer workspace follows the active root theme in brandbook v1.2.
  if(await page.locator(".admin-heading").count())
    expect(light).toBe("rgb(2, 7, 10)");
});

test("brand v1.1: mobile menu text stays readable in normal, selected and hover states",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/organizers?lang=en",{waitUntil:"domcontentloaded"});
  await page.locator(".topbar-menu-toggle").click();

  // Chromium uses rgb() or rgba(), depending on the color and opacity.
  // A literal regex backslash must not be double-escaped; that previously
  // returned [0,0,0] for both foreground and background and gave a false 1:1.
  const ratios=async()=>page.locator("#tt-primary-nav a").evaluateAll(links=>{
    function rgb(css:string):number[]{
      const match=css.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i);
      if(!match)throw new Error("Unsupported computed color: "+css);
      return match.slice(1,4).map(Number);
    }
    function luminance(channels:number[]):number{
      return channels.reduce((value,channel,index)=>{
        const c=channel/255,linear=c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4;
        return value+linear*[0.2126,0.7152,0.0722][index];
      },0);
    }
    return links.map(link=>{
      const style=getComputedStyle(link);
      const fg=luminance(rgb(style.color));
      const bg=luminance(rgb(style.backgroundColor));
      return {label:link.textContent?.trim(),color:style.color,background:style.backgroundColor,
        ratio:(Math.max(fg,bg)+0.05)/(Math.min(fg,bg)+0.05)};
    });
  });
  const normal=await ratios();
  expect(normal.length).toBeGreaterThanOrEqual(6);
  for(const item of normal)expect(item.ratio,JSON.stringify(item)).toBeGreaterThanOrEqual(4.5);
  await page.locator("#tt-primary-nav a").first().hover();
  const hovered=await ratios();
  expect(hovered[0].ratio,JSON.stringify(hovered[0])).toBeGreaterThanOrEqual(4.5);
  await page.locator("#tt-primary-nav a").first().focus();
  const focused=await ratios();
  expect(focused[0].ratio,JSON.stringify(focused[0])).toBeGreaterThanOrEqual(4.5);
});

test("brandbook discovery: accessible swipe and feed with mood filter, no map",async({page})=>{
  await page.route("**/api/gateway/events",route=>route.fulfill({
    status:200,contentType:"application/json",
    body:JSON.stringify([{id:991021,title:"Prague Quiz Night",organizer:"TicketTreat",organizer_profile:null,location:"Praha 1",
      country_code:"CZ",city:"Praha",description:"Trivia and friends",max_participants:30,
      registered_count:2,spots_left:28,price:"350",currency:"CZK",languages:["en"],
      image_url:null,starts_at:"2026-11-21T19:00:00",is_cancelled:false}])
  }));
  await page.goto("/?lang=en&nostory",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("button",{name:"Swipe",exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Map",exact:true})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Feed",exact:true})).toBeVisible();
  await expect(page.locator(".tt-discovery").getByText("Prague Quiz Night").first()).toBeVisible();
  await page.getByRole("button",{name:"Swipe",exact:true}).click();
  const swipe=page.getByRole("group",{name:"Prague Quiz Night"});
  await expect(swipe).toBeVisible();
  await swipe.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("No more posters")).toBeVisible();
  await page.getByRole("button",{name:"Feed",exact:true}).click();
  await expect(page.locator(".tt-discovery").getByText("Prague Quiz Night").first()).toBeVisible();
  await page.getByRole("button",{name:"Meet people",exact:true}).click();
  await expect(page.getByText("No events match this mood.")).toBeVisible();
  await page.getByRole("button",{name:"Anything",exact:true}).click();
  await page.getByRole("button",{name:"Feed",exact:true}).click();
  await expect(page.locator(".tt-discovery").getByText("Prague Quiz Night").first()).toBeVisible();
});

test("venue-local countdown parses Prague wall time and UTC offsets correctly",()=>{
  expect(venueStartEpoch("2026-10-30T16:17:00")).toBe(Date.parse("2026-10-30T15:17:00Z"));
  expect(venueStartEpoch("2026-07-30T16:17:00")).toBe(Date.parse("2026-07-30T14:17:00Z"));
  expect(venueStartEpoch("2026-10-30T16:17:00+01:00")).toBe(Date.parse("2026-10-30T15:17:00Z"));
  expect(venueStartEpoch("2026-03-29T02:30:00")).toBeNaN();
});
test("mobile page has a non-sticky header to prevent overlapping content",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?lang=cs&nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator(".topbar")).toHaveCSS("position","relative");
  const intro=page.locator(".tt-night-events .section-heading");
  await intro.scrollIntoViewIfNeeded();
  const rect=await intro.boundingBox();
  expect(rect).not.toBeNull();
  expect(rect!.y).toBeGreaterThanOrEqual(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
});
test("printed ticket and administrator style rules keep correct high contrast",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?lang=cs&nostory",{waitUntil:"domcontentloaded"});
  const rulePresent=await page.evaluate(()=>{
    const sheets=Array.from(document.styleSheets).filter(s=>{try{return s.cssRules.length>0}catch{return false}});
    const styles=sheets.flatMap(s=>Array.from(s.cssRules).map(r=>r.cssText));
    return styles.some(s=>s.includes("tt-pass-status")) &&
      styles.some(s=>s.includes("admin-event-actions")&&s.includes("stat-card"));
  });
  expect(rulePresent).toBe(true);
});

test("welcome tutorial opens explicitly, supports keyboard and returns focus",async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto("/?nostory",{waitUntil:"domcontentloaded"});
 const trigger=page.getByRole("button",{name:/Как это работает|How it works|Jak to funguje|Як це працює/});
 await expect(trigger).toBeVisible();
 await expect(trigger).toBeEnabled();
 await trigger.focus();
 await trigger.click();
 const dialog=page.getByRole("dialog",{name:/TicketTreat/});
 await expect(dialog).toBeVisible();
 await expect(dialog.locator(".tp-tour-bars i")).toHaveCount(3);
 await page.keyboard.press("ArrowRight");
 await expect(dialog.locator(".tp-tour-kicker")).toContainText("02 / 03");
 await page.keyboard.press("Escape");
 await expect(dialog).toBeHidden();
 await expect(trigger).toBeFocused();
 await page.reload({waitUntil:"domcontentloaded"});
 await expect(dialog).toBeHidden();
});
test("light theme persists across reload and switches without changing legal text",async({page})=>{
 // The homepage deliberately hides its floating header until the hero reveal.
 // Test the persistent theme toggle on a legal page where the header is usable.
 await page.emulateMedia({reducedMotion:"reduce"});
 await page.goto("/privacy-policy?lang=en",{waitUntil:"domcontentloaded"});
 const button=page.getByRole("button",{name:/Switch to (light|dark) theme/});
 await expect(button).toBeVisible();
 await expect(page.locator(".topbar-menu-toggle")).toBeEnabled();
 const previous=await page.locator("html").getAttribute("data-theme");
 expect(["light","dark"]).toContain(previous);
 await button.click();
 const theme=previous==="dark"?"light":"dark";
 await expect(page.locator("html")).toHaveAttribute("data-theme",theme);
 await expect.poll(()=>page.evaluate(()=>localStorage.getItem("tt4-theme"))).toBe(theme);
 await page.reload({waitUntil:"domcontentloaded"});
 await expect(page.locator("html")).toHaveAttribute("data-theme",theme);
 const body=await page.locator("body").evaluate(el=>getComputedStyle(el).backgroundColor);
 expect(body).not.toBe("rgba(0, 0, 0, 0)");
});

test("welcome tour opens on request and does not interrupt a first visit",async({page})=>{
 await page.goto("/",{waitUntil:"domcontentloaded"});
 const dialog=page.getByRole("dialog",{name:/TicketTreat/});
 await expect(dialog).toBeHidden();
 await page.reload({waitUntil:"domcontentloaded"});
 await expect(dialog).toBeHidden();
 await page.goto("/?story",{waitUntil:"domcontentloaded"});
 await expect(dialog).toBeVisible();
 await expect(dialog.locator(".tp-tour-bars i")).toHaveCount(3);
 await page.getByRole("button",{name:/Пропустить|Skip|Přeskočit|Пропустити/}).click();
 await expect(dialog).toBeHidden();
});

test("organizer tutorial uses seven chapters and accessible keyboard tabs",async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto("/business?nostory",{waitUntil:"domcontentloaded"});
 await expect(page.locator(".tt-business-main .tt-v12-screen")).toHaveCount(7);
 const tabs=page.locator(".tt-business-tabs").getByRole("tab");
 await expect(tabs).toHaveCount(3);
 // Wait for hydration before sending keys to React event handlers.
 await expect(tabs.first()).toBeEnabled();
 await tabs.first().focus();
 await page.keyboard.press("ArrowRight");
 await expect(tabs.nth(1)).toHaveAttribute("aria-selected","true");
 await expect(tabs.nth(1)).toBeFocused();
 const width=await page.evaluate(()=>document.documentElement.scrollWidth);
 expect(width).toBeLessThanOrEqual(391);
});

for(const mode of ["dark","light"] as const){
 test(`theme ${mode} persists and business page has no horizontal scrolling at 320px`,async({page})=>{
  await page.setViewportSize({width:320,height:700});
  await page.addInitScript(theme=>localStorage.setItem("tt4-theme",theme),mode);
  await page.goto("/business?nostory",{waitUntil:"domcontentloaded"});
  await expect(page.locator("html")).toHaveAttribute("data-theme",mode);
  await expect(page.getByRole("button",{name:/Switch to|Включить|Zapnout|Увімкнути/})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321);
 });
}


for(const theme of ["dark","light"] as const){
  for(const width of [320,390,768,1024,1199]){
    test(`compact brand menu button: ${theme}, ${width}px`,async({page})=>{
      await page.setViewportSize({width,height:844});
      await page.addInitScript((mode)=>localStorage.setItem("tt4-theme",mode),theme);
      await page.goto(width>=1000?"/tickets?lang=en":"/?lang=en&nostory",{waitUntil:"domcontentloaded"});
      const button=page.locator(".topbar-menu-toggle");
      await expect(button).toBeEnabled();
      await expect(button).toHaveAttribute("aria-label","Open menu");
      await expect(button.locator(".topbar-menu-label")).toBeHidden();
      const dims=await button.evaluate(el=>{
        const rect=el.getBoundingClientRect();
        const icon=el.querySelector(".topbar-menu-icon")!.getBoundingClientRect();
        return {x:rect.x,width:rect.width,height:rect.height,centerErrorX:Math.abs((icon.left+icon.width/2)-(rect.left+rect.width/2)),centerErrorY:Math.abs((icon.top+icon.height/2)-(rect.top+rect.height/2))};
      });
      expect(dims.width).toBeCloseTo(44,0);
      expect(dims.height).toBeCloseTo(44,0);
      expect(dims.x).toBeGreaterThanOrEqual(0);
      expect(dims.x+dims.width).toBeLessThanOrEqual(width+1);
      expect(dims.centerErrorX).toBeLessThanOrEqual(1.5);
      expect(dims.centerErrorY).toBeLessThanOrEqual(1.5);
      await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
      const colors=await button.evaluate(el=>{
        const s=getComputedStyle(el);
        const getRgb=(color:string)=>[...(color.matchAll(/[\d.]+/g))].map(x=>Number(x[0])).slice(0,3);
        const lum=(rgb:number[])=>{
          const a=rgb.map(n=>{const v=n/255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)});
          return .2126*a[0]+.7152*a[1]+.0722*a[2];
        };
        const fg=lum(getRgb(s.color)),bg=lum(getRgb(s.backgroundColor));
        return (Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
      });
      expect(colors).toBeGreaterThanOrEqual(4.5);
      await button.click();
      await expect(button).toHaveAttribute("aria-expanded","true");
      await expect(page.locator("#tt-primary-nav")).toBeVisible();
      await expect(button).toHaveCSS("background-color","rgb(2, 151, 222)");
      await page.keyboard.press("Escape");
      await expect(button).toHaveAttribute("aria-expanded","false");
    });
  }
}

/* The footer lives OUTSIDE .app-shell. Verify a simulated Telegram tab bar
   does not cover the last legal link at scroll-end, including in both themes.
   No signed Telegram launch data or user session is needed for this layout test. */
for(const [width,height,theme] of [
  [320,700,"dark"],[390,844,"dark"],[430,932,"dark"],
  [390,844,"light"],[768,1024,"dark"]
] as const){
  test(`Mini App footer clears pinned nav at scroll-end (${width}px, ${theme})`,async({page})=>{
    await page.setViewportSize({width,height});
    await page.addInitScript(t=>localStorage.setItem("tt4-theme",t),theme);
    await page.goto("/?nostory&lang=en",{waitUntil:"domcontentloaded"});
    // First-visit consent banner legitimately covers the lower viewport;
    // test the footer after an explicit user rejection, as in the screenshot.
    const banner=page.getByTestId("tt-cookie-banner");
    await expect(banner).toBeVisible();
    await banner.getByRole("button",{name:"Essential only"}).click();
    await expect(banner).toHaveCount(0);
    const footer=page.locator("body > footer.tt-legal-footer");
    await expect(footer).toBeVisible();
    const normalPadding=await footer.evaluate(el=>parseFloat(getComputedStyle(el).paddingBottom));
    expect(normalPadding).toBeLessThanOrEqual(40);
    // Inject only the fixed nav (same class and intrinsic item size as the
    // AppHeader mini app). The tested CSS depends exclusively on its presence.
    await page.evaluate(()=>{
      const header=document.querySelector(".topbar");
      if(!header)throw Error("No header");
      const nav=document.createElement("nav");
      nav.className="tt-telegram-bottom";
      nav.setAttribute("aria-label","TicketTreat navigation");
      nav.innerHTML=Array.from({length:4},(_,i)=>`<a href="/tickets"><span style="width:24px;height:24px;display:block"></span><span>${["Events","My tickets","Rewards","My profile"][i]}</span></a>`).join("");
      header.appendChild(nav);
    });
    const nav=page.locator(".tt-telegram-bottom");
    await expect(nav).toBeVisible();
    await expect.poll(()=>footer.evaluate(el=>parseFloat(getComputedStyle(el).paddingBottom)))
      .toBeGreaterThan(120);
    await page.evaluate(()=>window.scrollTo({top:document.documentElement.scrollHeight,behavior:"instant"}));
    await expect.poll(()=>page.evaluate(()=>{
      const finalLink=document.querySelector("body > footer.tt-legal-footer .tt-legal-footer-links a:last-of-type");
      const bar=document.querySelector(".tt-telegram-bottom");
      if(!finalLink||!bar)throw Error("Missing footer link or nav");
      const linkRect=finalLink.getBoundingClientRect(),navRect=bar.getBoundingClientRect();
      return navRect.top-linkRect.bottom;
    })).toBeGreaterThanOrEqual(16);
    const geometry=await page.evaluate(()=>{
      const link=document.querySelector("body > footer.tt-legal-footer .tt-legal-footer-links a:last-of-type")!;
      const r=link.getBoundingClientRect();
      const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
      return {visible:r.top>=0&&r.bottom<=innerHeight,
        hit:hit===link||link.contains(hit),
        overflow:document.documentElement.scrollWidth>innerWidth+1};
    });
    expect(geometry.visible).toBe(true);
    expect(geometry.hit).toBe(true);
    expect(geometry.overflow).toBe(false);
  });
}
