"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {adminTranslate} from "@/lib/admin-i18n";
import {listOrganizerApplications,decideOrganizer,requestOrganizerInformation,type PendingOrganizer,type OrganizerApplicationField} from "@/lib/api";
import {fields,labels,kinds,tickets} from "@/components/OrganizerApplicationFields";
import {getWebToken} from "@/lib/session";

export function OrganizerReviewClient(){
  const {language}=useLanguage();
  const tr=(phrase:string)=>adminTranslate(language,phrase);
  const [rows,setRows]=useState<PendingOrganizer[]>([]);
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const [asking,setAsking]=useState<number|null>(null);
  const [selected,setSelected]=useState<OrganizerApplicationField[]>([]);
  const locale=language==="cs"?"cs":"en";
  const cs=locale==="cs";
  async function ask(id:number){
    setBusy(true);setMessage("");
    try{await requestOrganizerInformation(id,selected);setAsking(null);setSelected([]);await reload();}
    catch(e){setMessage(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function reload(){setRows(await listOrganizerApplications());}
  useEffect(()=>{if(getWebToken())void reload().catch(e=>setMessage(String(e)));},[]);
  async function decide(id:number,approve:boolean){
    if(!window.confirm(approve?"Approve this verified organizer?":"Reject this organizer application?"))return;
    setBusy(true);setMessage("");
    try{await decideOrganizer(id,approve);await reload();}
    catch(e){setMessage(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/admin" className="back-link">{tr("Admin")}</Link>
    <h1>{tr("Organizer applications")}</h1>
    <p className="form-note">{tr("Applicants must verify their email. Global admin MFA is required to approve new event organizers.")}</p>
    {message&&<p className="state-card state-error" role="alert">{message}</p>}
    {rows.length===0?<p className="state-card">{tr("No pending applications.")}</p>:
    rows.map(x=><section className="panel form-stack" key={x.account_id}>
      <h3>Account #{x.account_id}</h3><p>{x.email}</p>
      <small>{new Date(x.created_at).toLocaleString()}</small>
      {x.details&&<>
        <h4>{x.details.project_name}</h4>
        <dl>{fields.filter(k=>k!=="project_name").map(k=><div key={k}><dt>{labels[locale][k]}</dt><dd style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{k==="organizer_type"?(kinds[locale][x.details!.organizer_type as keyof typeof kinds.en]||x.details!.organizer_type):k==="ticket_type"?(tickets[locale][x.details!.ticket_type as keyof typeof tickets.en]||x.details!.ticket_type):x.details![k]||"—"}</dd></div>)}</dl>
        {x.status==="needs_info"&&<p>{cs?"Čeká na doplnění: ":"Awaiting clarification: "}{x.requested_fields?.map(k=>labels[locale][k]).join(", ")}</p>}
        {x.status==="pending"&&<button className="button button-outline" disabled={busy} onClick={()=>{setAsking(asking===x.account_id?null:x.account_id);setSelected([]);}}>{cs?"Vyžádat doplnění":"Request information"}</button>}
        {asking===x.account_id&&x.status==="pending"&&<div className="form-stack">
          {fields.map(k=><label key={k}><input type="checkbox" checked={selected.includes(k)} onChange={e=>setSelected(prev=>e.target.checked?[...prev,k]:prev.filter(v=>v!==k))}/>{labels[locale][k]}</label>)}
          <button className="button button-primary" disabled={busy||!selected.length} onClick={()=>ask(x.account_id)}>{cs?"Odeslat žádost o doplnění":"Send clarification request"}</button>
        </div>}
      </>}
      <div className="profile-actions">
        <button className="button button-primary" disabled={busy||x.status==="needs_info"} onClick={()=>decide(x.account_id,true)}>{tr("Approve")}</button>
        <button className="button button-outline" disabled={busy} onClick={()=>decide(x.account_id,false)}>{tr("Reject")}</button>
      </div>
    </section>)}
  </main></div>;
}
