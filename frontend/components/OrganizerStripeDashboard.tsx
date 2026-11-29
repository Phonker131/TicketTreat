"use client";

import Script from "next/script";
import {FormEvent,useEffect,useRef,useState} from "react";
import {createStripeOrganizerAccount,createStripeOrganizerSession} from "@/lib/api";

const QA_RELAXED_AUTH=process.env.NEXT_PUBLIC_QA_RELAXED_AUTH==="true";

type ConnectInstance={create:(name:string)=>HTMLElement};
declare global {interface Window {StripeConnect?:{
  init:(options:{publishableKey:string;fetchClientSecret:()=>Promise<string>})=>ConnectInstance;
}}}
type Tab="payments"|"payouts"|"disputes-list"|"balance-report"|"payout-reconciliation-report"|"account-management"|"account-onboarding";

const TABS:Record<"en"|"cs",{title:string;subtitle:string;action:string;error:string;names:Record<Tab,string>}>= {
  en:{title:"Organizer payment dashboard",subtitle:"Your Stripe payments, refunds, disputes, payouts and account details — managed here in TicketTreat. Stripe verification and processing fees still apply.",action:"Open payment dashboard",error:"Payment tools are unavailable. Check your Stripe connection, finance MFA and the payment feature settings.",names:{payments:"Payments and refunds",payouts:"Balance and payouts","disputes-list":"Disputes","balance-report":"Balance report","payout-reconciliation-report":"Payout report","account-management":"Payout details and settings","account-onboarding":"Verification"}},
  cs:{title:"Platební centrum pořadatele",subtitle:"Platby, vrácení peněz, spory, výplaty a údaje účtu Stripe spravujete přímo v TicketTreat. Ověření u Stripe a poplatky za zpracování stále platí.",action:"Otevřít platební centrum",error:"Platební funkce nejsou dostupné. Zkontrolujte propojení Stripe, MFA a nastavení plateb.",names:{payments:"Platby a vratky",payouts:"Zůstatek a výplaty","disputes-list":"Spory","balance-report":"Výpis zůstatku","payout-reconciliation-report":"Přehled výplat","account-management":"Bankovní údaje a nastavení","account-onboarding":"Ověření"}},
};

export function OrganizerStripeDashboard({language}:{language:string}){
  const t=TABS[language==="cs"?"cs":"en"];
  const [scriptReady,setScriptReady]=useState(false);
  const [connect,setConnect]=useState<ConnectInstance|null>(null);
  const [tab,setTab]=useState<Tab>("payments");
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(false);
  const bannerRoot=useRef<HTMLDivElement|null>(null);
  const contentRoot=useRef<HTMLDivElement|null>(null);

  async function openDashboard(){
    if(!window.StripeConnect||loading)return;
    setLoading(true);setError("");
    try{
      // A freshly issued one-use AccountSession is never stored or logged.
      let first:{client_secret:string;publishable_key:string}|null=await createStripeOrganizerSession();
      const current=window.StripeConnect.init({
        publishableKey:first.publishable_key,
        fetchClientSecret:async()=>{
          if(first){const secret=first.client_secret;first=null;return secret;}
          return (await createStripeOrganizerSession()).client_secret;
        },
      });
      setConnect(current);
    }catch{setError(t.error);}
    finally{setLoading(false);}
  }
  useEffect(()=>{
    if(!connect||!bannerRoot.current)return;
    const banner=connect.create("notification-banner");
    bannerRoot.current.appendChild(banner);
    return()=>{banner.remove();};
  },[connect]);
  useEffect(()=>{
    if(!connect||!contentRoot.current)return;
    const element=connect.create(tab);
    contentRoot.current.appendChild(element);
    return()=>{element.remove();};
  },[connect,tab]);

  return <section className="panel form-stack tt-organizer-stripe">
    <h2>{t.title}</h2><p className="form-note">{t.subtitle}</p>
    <Script src="https://connect-js.stripe.com/v1.0/connect.js" strategy="afterInteractive"
      onReady={()=>setScriptReady(true)} onError={()=>setError(t.error)}/>
    {error&&<p role="alert" className="state-card state-error">{error}</p>}
    {!connect?<button className="button button-primary" type="button" onClick={()=>void openDashboard()}
      disabled={!scriptReady||loading}>{loading?"…":t.action}</button>:<>
      <div ref={bannerRoot} aria-live="polite"/>
      <div className="tt-stripe-nav" role="tablist" aria-label={t.title}>
        {(Object.keys(t.names) as Tab[]).map(name=><button key={name} type="button"
          role="tab" aria-selected={tab===name} className={`button ${tab===name?"button-primary":"button-outline"}`}
          onClick={()=>setTab(name)}>{t.names[name]}</button>)}
      </div>
      <div ref={contentRoot} className="tt-stripe-dashboard-content" role="tabpanel"/>
    </>}
  </section>;
}

export function OrganizerStripeSetup({language,onConnected}:{language:string;onConnected:()=>void}){
  const cs=language==="cs";
  const [entity,setEntity]=useState<"individual"|"company">("individual");
  const [code,setCode]=useState("");
  const [pending,setPending]=useState(false);
  const [error,setError]=useState("");
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();setPending(true);setError("");
    try{
      await createStripeOrganizerAccount({country:"CZ",entity_type:entity,dashboard:"full",mfa_code:QA_RELAXED_AUTH?"000000":code});
      setCode("");onConnected();
    }catch(e){setError(e instanceof Error?e.message:"stripe_setup_unavailable");}
    finally{setPending(false);}
  }
  return <section className="panel form-stack tt-organizer-stripe">
    <h2>{cs?"Připojit platby pořadatele":"Connect organizer payments"}</h2>
    <p className="form-note">{cs?
      "Registrace proběhne přímo v TicketTreat. Stripe bude vyžadovat ověření totožnosti a bankovního účtu. Peníze z přímých plateb jsou vedeny na vašem Stripe účtu; poplatky Stripe platí pořadatel. Zatím podporujeme české pořadatele.":
      "You can set up payments inside TicketTreat without separately signing up on Stripe's website. Stripe still requires identity and bank verification. Direct payments belong to your Stripe account; the organizer pays Stripe processing fees. Initial self-service onboarding is for Czech organizers."}</p>
    <form className="form-stack" onSubmit={e=>void submit(e)}>
      <label>{cs?"Forma podnikání (Česko)":"Business type (Czechia)"}
        <select value={entity} onChange={e=>setEntity(e.target.value as typeof entity)}>
          <option value="individual">{cs?"OSVČ / fyzická osoba":"Sole proprietor / individual"}</option>
          <option value="company">{cs?"Společnost / právnická osoba":"Registered company"}</option>
        </select>
      </label>
      <p className="form-note">{cs?
        "Vytvoří se účet s plným přístupem ke Stripe Dashboard, jehož platby a výplaty lze spravovat i přímo v TicketTreat. Stripe vybírá poplatky přímo od pořadatele a nese odpovědnost za záporný zůstatek. Ověření totožnosti u Stripe je povinné.":
        "A full Stripe Dashboard account will be created. You can still manage its payments and payouts inside TicketTreat. Stripe charges processing fees to the organizer and holds negative-balance liability. Stripe identity verification is required."}</p>
      {!QA_RELAXED_AUTH&&<label>{cs?"Nový šestimístný kód MFA":"Fresh six-digit MFA code"}
        <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
          required value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,""))}/>
      </label>}
      <button className="button button-primary" type="submit" disabled={pending||(!QA_RELAXED_AUTH&&code.length!==6)}>
        {pending?"…":cs?"Vytvořit zabezpečený platební účet":"Create secure payment account"}</button>
    </form>
    {error&&<p role="alert" className="state-card state-error">{error}</p>}
  </section>;
}
