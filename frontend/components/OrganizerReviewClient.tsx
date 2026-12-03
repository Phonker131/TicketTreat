"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {adminTranslate} from "@/lib/admin-i18n";
import {listOrganizerApplications,decideOrganizer,requestOrganizerInformation,type PendingOrganizer,type OrganizerApplicationField,type OrganizerFormatCategory,type OrganizerReasonCode,type OrganizerDecisionPayload} from "@/lib/api";
import {fields,labels,kinds,tickets} from "@/components/OrganizerApplicationFields";
import {getWebToken} from "@/lib/session";

const formatLabels={cs:{community:"Komunitní / společenská",themed:"Tematická / zážitková",music_themed:"Hudebně tematická (nikoli koncert)",borderline:"Hraniční formát – druhé posouzení",excluded:"Mimo zaměření (koncert, křest alba, afterparty)",unknown:"Nelze zatím určit"},en:{community:"Community / social",themed:"Themed / experience",music_themed:"Music-themed (not a concert)",borderline:"Borderline – second review",excluded:"Outside scope (concert, album launch, afterparty)",unknown:"Not yet determined"}};
const reasonLabels={cs:{format:"Nesoulad se zaměřením",verification:"Nesplněné podmínky ověření",compliance:"Bezpečnostní nebo právní důvod"},en:{format:"Outside platform scope",verification:"Verification requirements not met",compliance:"Safety or legal reason"}};

export function OrganizerReviewClient(){
  const {language}=useLanguage();
  const tr=(phrase:string)=>adminTranslate(language,phrase);
  const [rows,setRows]=useState<PendingOrganizer[]>([]);
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const [asking,setAsking]=useState<number|null>(null);
  const [selected,setSelected]=useState<OrganizerApplicationField[]>([]);
  const [editing,setEditing]=useState<number|null>(null);
  const [approve,setApprove]=useState(true);
  const [category,setCategory]=useState<OrganizerFormatCategory|"">("");
  const [reasonCode,setReasonCode]=useState<OrganizerReasonCode|"">("");
  const [reason,setReason]=useState("");
  const [decisionLanguage,setDecisionLanguage]=useState<"cs"|"en">("en");
  const locale=language==="cs"?"cs":"en";
  const cs=locale==="cs";
  async function ask(id:number){
    setBusy(true);setMessage("");
    try{await requestOrganizerInformation(id,selected);setAsking(null);setSelected([]);setEditing(null);await reload();}
    catch(e){setMessage(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function reload(){setRows(await listOrganizerApplications());}
  useEffect(()=>{if(getWebToken())void reload().catch(e=>setMessage(String(e)));},[]);
  function begin(x:PendingOrganizer,yes:boolean){
    setEditing(x.account_id);setAsking(null);setApprove(yes);setCategory("");setReasonCode("");setReason("");
    setDecisionLanguage(x.details?.language||locale);
  }
  async function decide(x:PendingOrganizer,payload:OrganizerDecisionPayload){
    if(!window.confirm(cs?"Potvrdit rozhodnutí o této žádosti?":"Confirm this application decision?"))return;
    setBusy(true);setMessage("");
    try{await decideOrganizer(x.account_id,payload);setEditing(null);await reload();}
    catch(e){setMessage(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/admin" className="back-link">{tr("Admin")}</Link>
    <h1>{tr("Organizer applications")}</h1>
    <p className="form-note">{cs?"Posuzujte formát akce, nikoli osobní charakteristiky pořadatele nebo publika. Koncerty, křty alb a afterparty interpretů nejsou v aktuálním zaměření. Hraniční schválení vyžaduje druhého správce.":"Assess the event format, not personal characteristics of the organizer or audience. Concerts, album launches and artist afterparties are outside scope. Borderline approvals require a second admin."}</p>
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
        {x.status==="pending"&&<button className="button button-outline" disabled={busy} onClick={()=>{setAsking(asking===x.account_id?null:x.account_id);setSelected([]);setEditing(null);}}>{cs?"Vyžádat doplnění":"Request information"}</button>}
        {asking===x.account_id&&x.status==="pending"&&<div className="form-stack">
          {fields.map(k=><label key={k}><input type="checkbox" checked={selected.includes(k)} onChange={e=>setSelected(prev=>e.target.checked?[...prev,k]:prev.filter(v=>v!==k))}/>{labels[locale][k]}</label>)}
          <button className="button button-primary" disabled={busy||!selected.length} onClick={()=>ask(x.account_id)}>{cs?"Odeslat žádost o doplnění":"Send clarification request"}</button>
        </div>}
      </>}
      {x.review_proposal?<div className="state-card form-stack">
        <strong>{cs?"Čeká na druhého správce":"Awaiting second admin"}</strong>
        <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{x.review_proposal.decision.reason}</p>
        <button className="button button-primary" disabled={busy||!x.can_confirm_review||!x.revision} onClick={()=>{const proposal=x.review_proposal;if(proposal&&x.revision)void decide(x,{approve:true,revision:x.revision,format_category:proposal.decision.format_category,reason_code:proposal.decision.reason_code,reason:proposal.decision.reason,language:proposal.decision.language});}}>{cs?"Potvrdit druhé posouzení":"Confirm second review"}</button>
        {x.can_confirm_review&&<button className="button button-outline" disabled={busy||!x.revision} onClick={()=>begin(x,false)}>{cs?"Nesouhlasím – odůvodnit zamítnutí":"Disagree – explain rejection"}</button>}
        {!x.can_confirm_review&&<small>{cs?"Stejný správce nemůže potvrdit vlastní návrh.":"The same admin cannot confirm their own proposal."}</small>}
      </div>:<div className="profile-actions">
        <button className="button button-primary" disabled={busy||x.status==="needs_info"||!x.revision} onClick={()=>begin(x,true)}>{tr("Approve")}</button>
        <button className="button button-outline" disabled={busy||!x.revision} onClick={()=>begin(x,false)}>{tr("Reject")}</button>
      </div>}
      {editing===x.account_id&&(!x.review_proposal||(!approve&&x.can_confirm_review))&&<form className="form-stack" onSubmit={e=>{e.preventDefault();if(!category||!x.revision)return;void decide(x,{approve,format_category:category,reason_code:approve?null:reasonCode||null,reason:reason.trim(),language:decisionLanguage,revision:x.revision});}}>
        <h4>{approve?(cs?"Schválení":"Approval"):(cs?"Zamítnutí":"Rejection")}</h4>
        <label>{cs?"Formát akce":"Event format"}<select required value={category} onChange={e=>{setCategory(e.target.value as OrganizerFormatCategory|"");setReasonCode("");}}><option value="">{cs?"Vyberte":"Select"}</option>{Object.entries(formatLabels[locale]).filter(([k])=>!approve||!["unknown","excluded"].includes(k)).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
        {!approve&&<label>{cs?"Důvod zamítnutí":"Rejection reason"}<select required value={reasonCode} onChange={e=>setReasonCode(e.target.value as OrganizerReasonCode|"")}><option value="">{cs?"Vyberte":"Select"}</option>{Object.entries(reasonLabels[locale]).filter(([k])=>k!=="format"||category==="excluded").map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>}
        <label>{cs?"Jazyk odůvodnění":"Language of explanation"}<select value={decisionLanguage} disabled={!!x.details?.language} onChange={e=>setDecisionLanguage(e.target.value as "cs"|"en")}><option value="cs">Čeština</option><option value="en">English</option></select></label>
        <label>{cs?"Konkrétní odůvodnění (12–500 znaků)":"Specific explanation (12–500 characters)"}<textarea required minLength={12} maxLength={500} rows={3} value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <small>{cs?"Při zamítnutí obdrží žadatel toto odůvodnění v účtu a e-mailem, je-li doručení dostupné.":"On rejection the applicant receives this explanation in their account and by email if delivery is available."}</small>
        <div className="profile-actions">
          <button type="submit" className="button button-primary" disabled={busy||!category||reason.trim().length<12||(!approve&&!reasonCode)}>{approve&&category==="borderline"?(cs?"Předat druhému správci":"Request second review"):(cs?"Potvrdit rozhodnutí":"Confirm decision")}</button>
          <button type="button" className="button button-outline" disabled={busy} onClick={()=>setEditing(null)}>{cs?"Zrušit":"Cancel"}</button>
        </div>
      </form>}
    </section>)}
  </main></div>;
}
