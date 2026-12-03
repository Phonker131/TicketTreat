"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {adminTranslate} from "@/lib/admin-i18n";
import {getOrganizerApplication,applyAsOrganizer,type OrganizerApplicationStatus} from "@/lib/api";
import {getWebToken} from "@/lib/session";
import {ApplicationFields,emptyApplication} from "@/components/OrganizerApplicationFields";
import type {LanguageCode} from "@/lib/types";
const WORDS:Record<LanguageCode,Record<string,string>>={"en":{"intro":"TicketTreat manually reviews organizer applications. You need a verified email address. Approved organizers must enable two-factor authentication before managing events.","role":"Account role","status":"Application status","participant":"Participant","organizer":"Organizer","global_admin":"Global administrator","none":"Not submitted","pending":"Under review","approved":"Approved","rejected":"Rejected","login":"Please sign in first."},"cs":{"intro":"TicketTreat posuzuje žádosti pořadatelů ručně. Je potřeba ověřený e-mail. Schválení pořadatelé musí před správou akcí zapnout dvoufaktorové ověření.","role":"Role účtu","status":"Stav žádosti","participant":"Účastník","organizer":"Pořadatel","global_admin":"Hlavní administrátor","none":"Nepodáno","pending":"Ve schvalování","approved":"Schváleno","rejected":"Zamítnuto","login":"Nejdříve se přihlaste."},"ru":{"intro":"TicketTreat рассматривает заявки организаторов вручную. Нужен подтверждённый email. После одобрения для управления мероприятиями необходимо включить двухфакторную защиту.","role":"Роль аккаунта","status":"Статус заявки","participant":"Участник","organizer":"Организатор","global_admin":"Главный администратор","none":"Не подана","pending":"На рассмотрении","approved":"Одобрена","rejected":"Отклонена","login":"Сначала войди в аккаунт."},"uk":{"intro":"TicketTreat розглядає заявки організаторів вручну. Потрібен підтверджений email. Після схвалення для керування подіями треба ввімкнути двофакторний захист.","role":"Роль акаунта","status":"Статус заявки","participant":"Учасник","organizer":"Організатор","global_admin":"Головний адміністратор","none":"Не подано","pending":"На розгляді","approved":"Схвалено","rejected":"Відхилено","login":"Спочатку увійди до акаунта."}};
export function OrganizerApplyClient(){
  const {language}=useLanguage();
  const tr=(phrase:string)=>adminTranslate(language,phrase);
  const txt=WORDS[language];
  const [data,setData]=useState<OrganizerApplicationStatus|null>(null);
  const [details,setDetails]=useState(emptyApplication);
  const locale=language==="cs"?"cs":"en";
  const cs=locale==="cs";
  const load=async()=>{const result=await getOrganizerApplication();setData(result);if(result.details)setDetails({...result.details,truthful:false});};
  const [error,setError]=useState("");const [busy,setBusy]=useState(false);
  useEffect(()=>{if(getWebToken())load().catch(e=>setError(String(e)));
    else setError("msg:login");},[]);
  async function apply(){
    setBusy(true);setError("");
    try{await applyAsOrganizer({...details,language:locale});await load();}
    catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}
  }
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/profile" className="back-link">{tr("Profile")}</Link>
    <h1>{tr("Become an organizer")}</h1>
    <p className="form-note">{txt.intro}</p>
    <section className="panel form-stack" aria-labelledby="organizer-scope">
      <h2 id="organizer-scope">{cs?"Zaměření platformy":"Event formats we support"}</h2>
      <p>{cs?"TicketTreat se zaměřuje na menší komunitní, společenské, tematické a zážitkové akce. Hudebně tematické večery, taneční akce a doprovodná hudba jsou možné.":"TicketTreat focuses on smaller community, social, themed and experience-based events. Music-themed evenings, dance events and accompanying music may be eligible."}</p>
      <p>{cs?"V současné fázi nepodporujeme koncerty, koncertně zaměřené festivaly a DJ show, turné, křty alb a singlů zaměřené na interpreta ani afterparty spojené s interpretem nebo koncertem.":"At this stage we do not support concerts, concert-led festivals and DJ shows, tours, artist-focused album or single launches, or artist- or concert-related afterparties."}</p>
      <small>{cs?"Rozhoduje skutečný účel akce, nikoli osobnost pořadatele nebo návštěvníků. Schválení nezaručuje dostupnost online plateb.":"We assess the actual event format, not personal characteristics of organizers or attendees. Approval does not enable online payments by itself."}</small>
    </section>
    {error==="msg:login"?<section className="panel form-stack"><p>{txt.login}</p><Link href="/login" className="button button-primary">{language==="cs"?"Přihlásit se":language==="ru"?"Войти":language==="uk"?"Увійти":"Log in"}</Link></section>:
     error&&<div className="state-card state-error" role="alert">{error}</div>}
    {data&&<section className="panel form-stack">
      <p>{txt.role}: <strong>{txt[data.role]||data.role}</strong></p>
      <p>{txt.status}: <strong>{data.status==="needs_info"?(cs?"Čeká na doplnění":"Information requested"):(txt[data.status]||data.status)}</strong></p>
      {data.status==="rejected"&&data.decision&&<div className="state-card">
        <h3>{cs?"Odůvodnění rozhodnutí":"Reason for decision"}</h3>
        <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}} lang={data.decision.language}>{data.decision.reason}</p>
        <p>{cs?"Při jiném formátu akce nebo změně okolností můžete podat novou žádost. O přezkum požádejte prostřednictvím podpory.":"For a different event format or changed circumstances, you may submit a new application. Contact support to request a review."}</p>
        <Link href="/support" className="button button-outline">{cs?"Kontaktovat podporu":"Contact support"}</Link>
      </div>}
      {data.second_review_pending&&<p>{cs?"Probíhá druhé nezávislé posouzení.":"A second independent review is in progress."}</p>}
      {data.role==="participant"&&["none","rejected","needs_info"].includes(data.status)&&(
        <form className="form-stack" onSubmit={e=>{e.preventDefault();void apply();}}>
          {data.status==="needs_info"&&<p>{cs?"Doplňte označené údaje a odešlete žádost znovu.":"Please update the marked information and resubmit."}</p>}
          <ApplicationFields value={details} onChange={setDetails} locale={locale} requested={data.requested_fields}/>
          <button type="submit" className="button button-primary" disabled={busy}>{tr("Submit application")}</button>
        </form>)}
      {data.role==="organizer"&&<Link href="/security/mfa" className="button button-primary">{tr("Configure MFA")}</Link>}
    </section>}
  </main></div>;
}