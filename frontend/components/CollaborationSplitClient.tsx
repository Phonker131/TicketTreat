"use client";

import Link from "next/link";
import {useCallback,useEffect,useState,use} from "react";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {getWebToken} from "@/lib/session";
import {userFacingError} from "@/lib/user-facing-errors";
import {getCollaborationSplit,proposeCollaborationSplit,decideCollaborationSplit,previewCollaborationSplit} from "@/lib/api";
import type {CollaborationSplitShare,CollaborationSplitState} from "@/lib/api";

const COPY={
  en:{title:"Collaboration payment terms — test",back:"Collaborations",test:"Sandbox only. No charges, payouts, transfers, or real payment links are enabled.",
    intro:"Each organization must approve the same version. The default is 50/50 for two organizers; changing the percentage clears earlier approvals.",
    propose:"Propose distribution",default:"Propose default split",percent:"Share (%)",total:"Total",pending:"Awaiting approval",approved:"Approved by everyone",rejected:"Rejected",stale:"Organizer membership changed. Create a new proposal.",
    approve:"Approve this exact split",reject:"Reject",consent:"I confirm these percentages on behalf of my organizer account (test only).",
    preview:"Rounding preview",smallest:"Amount in smallest currency units (e.g. CZK haléř)",calculate:"Calculate (no payment)",none:"No proposal yet.",invalid:"Shares must be positive and sum to exactly 100%.",
    updated:"Saved. The other organizer must confirm separately.",signed:"Decision recorded.",notLive:"This is not an agreement to collect or distribute real money."},
  cs:{title:"Podmínky rozdělení plateb — test",back:"Spolupráce",test:"Pouze testování. Žádné skutečné platby, výplaty ani převody nejsou aktivní.",
    intro:"Každý pořadatel musí schválit stejnou verzi. Výchozí podíl pro dva pořadatele je 50/50; změna procent ruší předchozí schválení.",
    propose:"Navrhnout podíly",default:"Navrhnout výchozí podíly",percent:"Podíl (%)",total:"Součet",pending:"Čeká na schválení",approved:"Schváleno všemi",rejected:"Odmítnuto",stale:"Složení pořadatelů se změnilo. Vytvořte nový návrh.",
    approve:"Schválit přesně toto rozdělení",reject:"Odmítnout",consent:"Potvrzuji uvedené podíly za svůj účet pořadatele (pouze test).",
    preview:"Náhled zaokrouhlení",smallest:"Částka v nejmenších jednotkách (např. haléře CZK)",calculate:"Spočítat (bez platby)",none:"Zatím žádný návrh.",invalid:"Podíly musí být kladné a součet přesně 100 %.",
    updated:"Uloženo. Druhý pořadatel musí návrh samostatně potvrdit.",signed:"Rozhodnutí zaznamenáno.",notLive:"Nejde o souhlas s příjmem ani rozdělováním skutečných peněz."}
};

export function CollaborationSplitClient({params}:{params:Promise<{eventId:string}>}){
  const {eventId:rawId}=use(params);
  const eventId=Number(rawId);
  const {language}=useLanguage();
  const w=COPY[language==="cs"?"cs":"en"];
  const [state,setState]=useState<CollaborationSplitState|null>(null);
  const [shares,setShares]=useState<CollaborationSplitShare[]>([]);
  const [consent,setConsent]=useState(false);
  const [amountMinor,setAmountMinor]=useState("101");
  const [preview,setPreview]=useState<{organization_account_id:number;amount_minor:number}[]|null>(null);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);

  const refresh=useCallback(async()=>{
    const token=getWebToken();
    if(!token)throw new Error("login_required");
    const data=await getCollaborationSplit(token,eventId);
    setState(data);
    setShares(data.proposal?.membership_current?data.proposal.shares:data.default_shares);
    setPreview(null);setConsent(false);
  },[eventId]);

  useEffect(()=>{
    let active=true;
    if(!Number.isSafeInteger(eventId)||eventId<=0){setError("Invalid event ID");setLoading(false);return;}
    refresh().catch(e=>{if(active)setError(userFacingError(e,language))})
      .finally(()=>{if(active)setLoading(false)});
    return()=>{active=false};
  },[eventId,refresh,language]);

  async function act(run:(token:string)=>Promise<unknown>,message:string){
    const token=getWebToken();if(!token){setError("login_required");return;}
    setBusy(true);setError("");setNotice("");
    try {await run(token);await refresh();setNotice(message);}
    catch(e){setError(userFacingError(e,language));}
    finally {setBusy(false);}
  }

  async function calculate(){
    const token=getWebToken();if(!token){setError("login_required");return;}
    setBusy(true);setError("");setPreview(null);
    try {const result=await previewCollaborationSplit(token,eventId,Number(amountMinor));
      setPreview(result.allocations);}
    catch(e){setError(userFacingError(e,language));}
    finally {setBusy(false);}
  }

  const sum=shares.reduce((a,s)=>a+s.basis_points,0);
  const valid=shares.length>=2&&shares.every(s=>Number.isSafeInteger(s.basis_points)&&s.basis_points>0)&&sum===10000;
  const current=state?.proposal;
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/admin/collaborations" className="back-link">← {w.back}</Link>
    <div className="admin-heading"><div><h1>{w.title}</h1><p>{w.intro}</p></div></div>
    <div className="state-card" role="note"><strong>{w.test}</strong><p>{w.notLive}</p></div>
    {error&&<div className="state-card state-error" role="alert">{error}</div>}
    {notice&&<div className="success-banner" role="status">{notice}</div>}
    {loading?<div className="state-card">…</div>:state&&<>
      <section className="panel form-stack" style={{marginTop:20}}>
        <h2>{current?`${w.propose} · v${current.version}`:w.none}</h2>
        {current&&<p>{current.membership_current?
          (current.status==="approved"?w.approved:current.status==="rejected"?w.rejected:w.pending):w.stale}</p>}
        {shares.map(row=><div key={row.organization_account_id} className="form-stack">
          <label htmlFor={`share-${row.organization_account_id}`}>{row.organizer_name||`#${row.organization_account_id}`} — {w.percent}
            {current?.membership_current&&row.approved?" ✓":""}</label>
          <input id={`share-${row.organization_account_id}`} type="number" min="0.01" max="100" step="0.01"
            value={(row.basis_points/100).toFixed(2)}
            onChange={e=>{const bps=Math.round(Number(e.target.value)*100);
              setShares(old=>old.map(s=>s.organization_account_id===row.organization_account_id?{...s,basis_points:Number.isFinite(bps)?bps:0}:s));}}
            disabled={busy||(current?.status==="pending"&&current.membership_current)}/>
        </div>)}
        <p>{w.total}: {(sum/100).toFixed(2)}% {!valid&&`— ${w.invalid}`}</p>
        <div className="admin-event-actions">
          <button type="button" className="button button-outline" disabled={busy}
            onClick={()=>void act(t=>proposeCollaborationSplit(t,eventId),w.updated)}>{w.default}</button>
          <button type="button" className="button button-primary" disabled={busy||!valid||current?.status==="pending"&&current.membership_current}
            onClick={()=>void act(t=>proposeCollaborationSplit(t,eventId,shares),w.updated)}>{w.propose}</button>
        </div>
      </section>
      {current?.status==="pending"&&current.membership_current&&<section className="panel form-stack" style={{marginTop:20}}>
        <h2>{w.pending}</h2>
        <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> {w.consent}</label>
        <div className="admin-event-actions">
          <button type="button" className="button button-primary" disabled={busy||!consent}
            onClick={()=>void act(t=>decideCollaborationSplit(t,eventId,true,current.id),w.signed)}>{w.approve}</button>
          <button type="button" className="button button-outline" disabled={busy}
            onClick={()=>void act(t=>decideCollaborationSplit(t,eventId,false,current.id),w.signed)}>{w.reject}</button>
        </div>
      </section>}
      {current?.status==="approved"&&current.membership_current&&<section className="panel form-stack" style={{marginTop:20}}>
        <h2>{w.preview}</h2>
        <label htmlFor="split-amount">{w.smallest}</label>
        <input id="split-amount" type="number" min="0" max="100000000" step="1" value={amountMinor}
          onChange={e=>setAmountMinor(e.target.value)}/>
        <button type="button" className="button button-outline" disabled={busy||!/^\d+$/.test(amountMinor)||Number(amountMinor)>100000000}
          onClick={()=>void calculate()}>{w.calculate}</button>
        {preview?.map(p=><p key={p.organization_account_id}>#{p.organization_account_id}: {p.amount_minor}</p>)}
      </section>}
    </>}
  </main></div>;
}
