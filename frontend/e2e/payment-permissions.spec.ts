import {test,expect} from "@playwright/test";

test("wallet permissions are confined to checkout, with other browser restrictions intact",async({request})=>{
  for(const path of ["/","/profile","/admin/finance","/tickets","/checkout/9372"]){
    const reply=await request.get(path);
    expect(reply.ok(),path).toBe(true);
    const policy=reply.headers()["permissions-policy"];
    expect(policy,path).toContain("microphone=()");
    expect(policy,path).toContain("geolocation=()");
    expect(policy,path).toContain("camera=(self)");
    expect(policy,path).toMatch(path.startsWith("/checkout/")?/payment=\(self "https:\/\/js\.stripe\.com"\)/:/payment=\(\)/);
    if(path.startsWith("/checkout/"))expect(reply.headers()["cache-control"]).toContain("no-store");
  }
});
