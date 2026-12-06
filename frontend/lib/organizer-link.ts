import type {TicketTreatEvent} from "@/lib/types";

export function safeOrganizerUrl(value:string|null|undefined):string|undefined{
  if(!value||value.length>2048||/[\\\s\u0000-\u001f\u007f]/.test(value)||!value.startsWith("https://"))return undefined;
  try{
    const url=new URL(value);
    return url.protocol==="https:"&&url.hostname&&!url.username&&!url.password?url.href:undefined;
  }catch{return undefined;}
}

// The API only returns a published profile linked by event ownership.
// Never guess a host from a name, venue, or the ticketing platform's domain.
export function organizerIdentity(event:TicketTreatEvent):{name:string;url?:string;profile?:boolean}|undefined{
  const profile=event.organizer_profile;
  const name=profile?.display_name?.trim()||event.organizer?.trim();
  if(!name)return undefined;
  if(profile?.display_name?.trim()&&/^[a-z0-9](?:[a-z0-9-]{1,69}[a-z0-9])?$/.test(profile.slug)){
    return {name,url:"https://tickettreat.eu/organizers/"+profile.slug,profile:true};
  }
  const url=safeOrganizerUrl(event.organizer_url);
  return {name,...(url?{url}:{})};
}
