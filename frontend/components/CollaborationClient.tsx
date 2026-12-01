"use client";

import Link from "next/link";
import {FormEvent,useCallback,useEffect,useState} from "react";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {userFacingError} from "@/lib/user-facing-errors";
import {getWebToken} from "@/lib/session";
import {getManageMe,getManageEvents,getPublicOrganizers,getCollaborationInbox,
  inviteCoorganizer,acceptCollaboration,declineCollaboration,removeCollaboration} from "@/lib/api";
import type {CollaborationInbox} from "@/lib/api";
import type {ManageIdentity,ManageEvent,OrganizerPublicSummary} from "@/lib/types";

const COPY={
  en:{title:"Event collaborations",intro:"Invite another verified organizer to appear as a co-organizer on the same event. They must accept the invitation before the event appears on both profiles.",
    back:"Dashboard",incoming:"Invitations and shared events",outgoing:"Invited co-organizers",invite:"Invite organizer",
    event:"Choose event",organization:"Choose organizer",send:"Send invitation",accept:"Accept",decline:"Decline",leave:"Leave collaboration",revoke:"Remove",pending:"Awaiting acceptance",active:"Active",empty:"Nothing here yet.",split:"Split terms (test)",
    note:"Each organization keeps its own identity and team. Co-organizers cannot access your guest lists, payment details or admin rights. Paid bookings for shared events are disabled until both organizations approve a payment arrangement.",
    sent:"Invitation sent. The other organizer can accept in this dashboard.",changed:"Collaboration updated.",expired:"Expires",login:"Sign in to your organizer account.",confirm:"Remove this collaboration?"},
  cs:{title:"Společné pořádání akcí",intro:"Pozvěte dalšího ověřeného pořadatele, aby byl uveden u stejné akce. Akce se objeví na obou profilech až po přijetí pozvánky.",
    back:"Administrace",incoming:"Pozvánky a společné akce",outgoing:"Pozvaní spolupořadatelé",invite:"Pozvat pořadatele",
    event:"Vybrat akci",organization:"Vybrat pořadatele",send:"Odeslat pozvánku",accept:"Přijmout",decline:"Odmítnout",leave:"Odejít ze spolupráce",revoke:"Odebrat",pending:"Čeká na přijetí",active:"Aktivní",empty:"Zatím nic.",split:"Rozdělení plateb (test)",
    note:"Každá organizace má vlastní identitu a tým. Spolupořadatel nemá přístup k seznamům hostů, platbám ani administrátorským právům. Placené rezervace pro společné akce jsou pozastavené do schválení platebních podmínek oběma organizacemi.",
    sent:"Pozvánka byla odeslána. Druhý pořadatel ji může přijmout na této stránce.",changed:"Spolupráce byla aktualizována.",expired:"Platí do",login:"Přihlaste se do účtu pořadatele.",confirm:"Odebrat tuto spolupráci?"},
};

export function CollaborationClient(){
  const {language}=useLanguage();
  const w=COPY[language==="cs"?"cs":"en"];
  const [identity,setIdentity]=useState<ManageIdentity|null>(null);
  const [events,setEvents]=useState<ManageEvent[]>([]);
  const [organizers,setOrganizers]=useState<OrganizerPublicSummary[]>([]);
  const [inbox,setInbox]=useState<CollaborationInbox>({incoming:[],outgoing:[]});
  const [selectedEvent,setSelectedEvent]=useState(0);
  const [selectedOrganizer,setSelectedOrganizer]=useState("");
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);

  const refresh=useCallback(async()=>{
    const token=getWebToken();
    if(!token)throw new Error("login_required");
    const [me,ev,org,collabs]=await Promise.all([
      getManageMe(token),getManageEvents(token),getPublicOrganizers(),getCollaborationInbox(token)]);
    setIdentity(me);setEvents(ev);setOrganizers(org);setInbox(collabs);
    setSelectedEvent(old=>old||ev.find(e=>e.owner_account_id===me.account_id)?.id||0);
  },[]);

  useEffect(()=>{
    let active=true;
    refresh().catch(e=>{if(active)setError(userFacingError(e,language))})
      .finally(()=>{if(active)setLoading(false)});
    return()=>{active=false};
  },[refresh,language]);

  async function act(fn:(token:string)=>Promise<unknown>,sent=false){
    const token=getWebToken();
    if(!token){setError(w.login);return;}
    setBusy(true);setError("");setNotice("");
    try {await fn(token);await refresh();setNotice(sent?w.sent:w.changed);}
    catch(e){setError(userFacingError(e,language));}
    finally{setBusy(false);}
  }

  function invite(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(!selectedEvent||!selectedOrganizer)return;
    void act(token=>inviteCoorganizer(token,selectedEvent,selectedOrganizer),true);
  }

  const ownedEvents=identity?events.filter(e=>identity.role==="global_admin"||e.owner_account_id===identity.account_id):[];
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/admin" className="back-link">← {w.back}</Link>
    <div className="admin-heading"><div><h1>{w.title}</h1><p>{w.intro}</p></div></div>
    <div className="state-card" role="note">{w.note}</div>
    {error&&<div className="state-card state-error" role="alert">{error}</div>}
    {notice&&<div className="success-banner" role="status">{notice}</div>}
    {loading?<div className="state-card">…</div>:identity&&<>
      {ownedEvents.length>0&&<section className="panel form-stack" style={{marginTop:20}}>
        <h2>{w.invite}</h2>
        <form className="form-stack" onSubmit={invite}>
          <label htmlFor="collab-event">{w.event}</label>
          <select id="collab-event" required value={selectedEvent} onChange={e=>setSelectedEvent(Number(e.target.value))}>
            <option value={0} disabled>—</option>
            {ownedEvents.map(event=><option key={event.id} value={event.id}>{event.title}</option>)}
          </select>
          <label htmlFor="collab-organization">{w.organization}</label>
          <select id="collab-organization" required value={selectedOrganizer} onChange={e=>setSelectedOrganizer(e.target.value)}>
            <option value="" disabled>—</option>
            {organizers.map(o=><option key={o.slug} value={o.slug}>{o.display_name}</option>)}
          </select>
          <button type="submit" className="button button-primary" disabled={busy||!selectedEvent||!selectedOrganizer}>{w.send}</button>
        </form>
      </section>}
      <section className="panel" style={{marginTop:20}}><h2>{w.incoming}</h2>
        {!inbox.incoming.length&&<p>{w.empty}</p>}
        {inbox.incoming.map(row=><div key={row.event_id} className="tt-collab-row">
          <div><strong>{row.event_title}</strong><p>{row.owner_organizer_name} · {row.status==="active"?w.active:w.pending}</p>
          {row.status==="invited"&&row.expires_at&&<small>{w.expired}: {new Date(row.expires_at).toLocaleDateString(language==="cs"?"cs-CZ":"en-GB")}</small>}</div>
          <div className="admin-event-actions">
            {row.status==="invited"?<>
              <button type="button" className="button button-primary" disabled={busy} onClick={()=>void act(t=>acceptCollaboration(t,row.event_id))}>{w.accept}</button>
              <button type="button" className="button button-outline" disabled={busy} onClick={()=>void act(t=>declineCollaboration(t,row.event_id))}>{w.decline}</button>
            </>:<>
              <Link className="button button-outline" href={`/events/${row.event_id}`}>{w.event}</Link>
              <Link className="button button-outline" href={`/admin/collaborations/${row.event_id}/split`}>{w.split}</Link>
              <button type="button" className="button button-outline" disabled={busy} onClick={()=>{if(window.confirm(w.confirm))void act(t=>removeCollaboration(t,row.event_id,row.organization_account_id));}}>{w.leave}</button>
            </>}
          </div>
        </div>)}
      </section>
      <section className="panel" style={{marginTop:20}}><h2>{w.outgoing}</h2>
        {!inbox.outgoing.length&&<p>{w.empty}</p>}
        {inbox.outgoing.map(row=><div key={`${row.event_id}:${row.organization_account_id}`} className="tt-collab-row">
          <div><strong>{row.organizer_slug?<Link href={`/organizers/${row.organizer_slug}`}>{row.organizer_name}</Link>:row.organizer_name}</strong>
            <p>{row.event_title} · {row.status==="active"?w.active:w.pending}</p></div>
          {row.status==="active"&&<Link className="button button-outline" href={`/admin/collaborations/${row.event_id}/split`}>{w.split}</Link>}
          <button type="button" className="button button-outline" disabled={busy} onClick={()=>{if(window.confirm(w.confirm))void act(t=>removeCollaboration(t,row.event_id,row.organization_account_id));}}>{w.revoke}</button>
        </div>)}
      </section>
    </>}
  </main></div>;
}
