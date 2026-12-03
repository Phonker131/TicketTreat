"use client";
import type {OrganizerApplicationDetails,OrganizerApplicationField} from "@/lib/api";
export const fields:OrganizerApplicationField[]=["project_name","organizer_type","website","description","city","ticket_type"];
export const labels={
 en:{project_name:"Name or project",organizer_type:"Organizer type",website:"Website or social profile (optional)",description:"What events do you plan to organize?",city:"City",ticket_type:"Ticket type"},
 cs:{project_name:"Jméno nebo název projektu",organizer_type:"Typ pořadatele",website:"Web nebo sociální síť (nepovinné)",description:"Jaké akce plánujete pořádat?",city:"Město",ticket_type:"Typ vstupenek"}
};
export const kinds={
 en:{individual:"Individual",artist:"Artist / band",company:"Company",self_employed:"Self-employed",student:"Student group",nonprofit:"Nonprofit",agency:"Event agency",other:"Other"},
 cs:{individual:"Fyzická osoba",artist:"Umělec / kapela",company:"Společnost",self_employed:"OSVČ",student:"Studentská skupina",nonprofit:"Nezisková organizace",agency:"Eventová agentura",other:"Jiné"}
};
export const tickets={en:{free:"Free",paid:"Paid",both:"Both"},cs:{free:"Zdarma",paid:"Placené",both:"Obojí"}};
export function emptyApplication():OrganizerApplicationDetails{return {project_name:"",organizer_type:"",website:"",description:"",city:"",ticket_type:"",truthful:false,language:"en"};}
export function ApplicationFields({value,onChange,locale,requested=[]}:{value:OrganizerApplicationDetails;onChange:(value:OrganizerApplicationDetails)=>void;locale:"en"|"cs";requested?:OrganizerApplicationField[]}){
 const l=labels[locale],cs=locale==="cs";
 const set=(key:keyof OrganizerApplicationDetails,v:string|boolean)=>onChange({...value,[key]:v});
 const hint=(key:OrganizerApplicationField)=>requested.includes(key)?<small>{cs?"Požadováno k doplnění":"Clarification requested"}</small>:null;
 return <>
 <label>{l.project_name} *{hint("project_name")}<input value={value.project_name} required minLength={2} maxLength={120} onChange={e=>set("project_name",e.target.value)}/></label>
 <label>{l.organizer_type} *{hint("organizer_type")}<select required value={value.organizer_type} onChange={e=>set("organizer_type",e.target.value)}><option value="">{cs?"Vyberte":"Select"}</option>{Object.entries(kinds[locale]).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <label>{l.website}{hint("website")}<input type="url" maxLength={500} placeholder="https://" value={value.website} onChange={e=>set("website",e.target.value)}/></label>
 <label>{l.description} *{hint("description")}<textarea required minLength={15} maxLength={1500} rows={4} value={value.description} onChange={e=>set("description",e.target.value)}/></label>
 <label>{l.city} *{hint("city")}<input required minLength={2} maxLength={100} value={value.city} onChange={e=>set("city",e.target.value)}/></label>
 <label>{l.ticket_type} *{hint("ticket_type")}<select required value={value.ticket_type} onChange={e=>set("ticket_type",e.target.value)}><option value="">{cs?"Vyberte":"Select"}</option>{Object.entries(tickets[locale]).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <label><input type="checkbox" required checked={value.truthful} onChange={e=>set("truthful",e.target.checked)}/> {cs?"Potvrzuji pravdivost uvedených údajů.":"I confirm that the information provided is accurate."}</label>
 <small>{cs?"Údaje slouží pouze k posouzení žádosti.":"The information is used to review your application."} <a href="/privacy-policy">{cs?"Ochrana osobních údajů":"Privacy policy"}</a></small>
 </>;
}
