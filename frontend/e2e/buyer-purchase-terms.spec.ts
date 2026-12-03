import {test,expect} from "@playwright/test";

test("paid checkout requires explicit current purchase terms before opening Stripe",async({page})=>{
  const id=995022;
  const event={id,title:"CI purchase evidence",organizer:"CI seller",location:"Prague",
    description:"Synthetic event",price:"129.90",currency:"CZK",max_participants:5,
    registered_count:0,spots_left:5,stripe_checkout_required:true,payment_required:true,
    starts_at:"2027-01-15T19:00:00+01:00",is_cancelled:false,languages:["en","cs"]};
  const seller={legal_name:"CI seller",ico:"00177041",address:"Test address",claims_email:"seller@example.invalid"};
  const hash="a".repeat(64);
  const offer={quote_sha256:hash,release:{version:"test-v1",test_only:true,
    terms:{cs:{body:"Pouze zkušební podmínky",sha256:"b".repeat(64)},en:{body:"Synthetic purchase conditions",sha256:"c".repeat(64)}}},
    event:{event_id:id,title:event.title,location:event.location,starts_at:event.starts_at},
    seller,amount_minor:12990,currency:"CZK"};
  await page.addInitScript(()=>localStorage.setItem("tickettreat_web_auth","browser-session"));
  await page.route("**/api/gateway/demo/auth/me",route=>route.fulfill({json:{
    account_id:2,email:"buyer@example.invalid",first_name:"Buyer",last_name:"Test",role:"participant",
    guest:{id:2,first_name:"Buyer",last_name:"Test",email:"buyer@example.invalid",access_token:"ci-only"}
  }}));
  await page.route("**/api/gateway/events/"+id,route=>route.fulfill({json:event}));
  await page.route("**/api/gateway/demo/config",route=>route.fulfill({json:{demo_payment_mode:false,verified_accounts_required:true}}));
  await page.route("https://js.stripe.com/**",route=>route.fulfill({contentType:"application/javascript",body:"window.Stripe=function(){return {};};"}));
  let posts:unknown[]=[];
  await page.route("**/api/gateway/demo/me/events/"+id+"/stripe-checkout",route=>{
    if(route.request().method()==="POST"){
      posts.push(route.request().postDataJSON());
      return route.fulfill({status:409,json:{detail:"checkout_terms_changed"}});
    }
    return route.fulfill({json:{status:"not_started",available:true,expires_at:null,ticket_id:null,seller,purchase_offer:offer}});
  });
  await page.goto("/checkout/"+id+"?lang=en",{waitUntil:"domcontentloaded"});
  await expect(page.getByText("Synthetic purchase conditions",{exact:true})).toBeVisible();
  await expect(page.getByText("129.90 CZK",{exact:false}).first()).toBeVisible();
  const submit=page.getByRole("button",{name:"Continue to payment"});
  await expect(submit).toBeDisabled();
  expect(posts).toHaveLength(0);
  await page.getByRole("checkbox",{name:"I have reviewed the purchase terms and total price."}).check();
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect.poll(()=>posts.length).toBe(1);
  expect(posts[0]).toMatchObject({language:"en",terms_quote_sha256:hash,confirm_purchase_terms:true});
});
