/* TICKETTREAT CRITICAL — OWNER REVIEW REQUIRED
 * Frontend API requests and identity/session propagation; never expose backend credentials.
 * Do not change casually. Submit a PR and request @Phonker131 approval;
 * verify auth/security E2E tests and document the impact and recovery.
 * See docs/CRITICAL_CODE_AREAS.md. Comments are not access controls.
 */
import type {
  AdminEventTickets,
  TicketTreatEvent,
  DemoCheckoutResponse,
  DemoGuest,
  DemoTicket,
  WebAuthResult,
  WebProfile,
  TelegramAuthResult,
} from "@/lib/types";

const API_URL = "/api/gateway";
export type EventCategory={key:string;en:string;cs:string;active:boolean};
function browserWebSession():boolean{
  if(typeof window==="undefined")return false;
  // The old marker remains readable for one-time migration to TicketTreat keys.
  const storage=window.localStorage;
  return storage.getItem("tickettreat_web_auth")==="browser-session" ||
    storage.getItem("crowdly_demo_web_auth")==="browser-session";
}
function signedIdentityAvailable():boolean {
  if(typeof window==="undefined")return false;
  const browser=browserWebSession();
  const telegram=Boolean((window as Window & {Telegram?:{WebApp?:{initData?:string}}}).Telegram?.WebApp?.initData);
  return browser||telegram;
}


async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const websiteSession = browserWebSession();
  const telegramInitData =
    typeof window !== "undefined"
      ? (window as Window & {Telegram?: {WebApp?: {initData?: string}}}).Telegram?.WebApp?.initData
      : undefined;
  // Production TicketTreat API v1; previously deployed clients using /demo
  // remain supported by the server during the migration.
  const route = path.startsWith("/demo/") ? "/api/v1/" + path.slice("/demo/".length) : path;
  const response = await fetch(`${API_URL}${route}`, {
    cache: "no-store",
    ...init,
    headers: {
      Accept: "application/json",
      "X-TicketTreat-Client": "1",
      ...(websiteSession ? {Authorization: "Bearer browser-session"} : {}),
      ...(telegramInitData ? {"X-Telegram-Init-Data": telegramInitData} : {}),
      ...(init?.body ? {"Content-Type": "application/json"} : {}),
      ...(init?.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `API ${response.status}`;
    try {
      const payload = await response.json();
      const raw = payload?.detail ?? payload?.error;
      // FastAPI may return a structured error object for blocked privacy
      // erasure requests. String(object) would show "[object Object]".
      if (typeof raw === "string") detail = raw;
      else if (raw && typeof raw === "object") {
        const code = typeof raw.code === "string" ? raw.code :
          typeof raw.message === "string" ? raw.message : detail;
        const blockers = Array.isArray(raw.blockers)
          ? raw.blockers.filter((value:unknown):value is string=>typeof value==="string")
          : [];
        detail = [code, ...blockers].join(": ");
      }
    } catch {}
    const error = new Error(String(detail)) as Error & {status?: number};
    error.status = response.status;
    throw error;
  }

  return response.json() as Promise<T>;
}

export function getEvents(
  signal?: AbortSignal,
  includePast = false,
): Promise<TicketTreatEvent[]> {
  return request<TicketTreatEvent[]>(
    `/events${includePast ? "?include_past=true" : ""}`,
    {signal},
  );
}

/** Public discovery catalog, including archived categories for existing events. */
export function getEventCategories():Promise<EventCategory[]> {
  return request("/demo/event-categories");
}

/** Only server-authorized global admins may alter the platform category catalog. */
export function addEventCategory(en:string,cs:string):Promise<EventCategory[]> {
  return request("/demo/manage/event-categories",{method:"POST",body:JSON.stringify({en,cs})});
}
export function setEventCategoryActive(key:string,active:boolean):Promise<EventCategory[]> {
  return request(`/demo/manage/event-categories/${encodeURIComponent(key)}`,{method:"PUT",body:JSON.stringify({active})});
}
export function renameEventCategory(key:string,en:string,cs:string):Promise<EventCategory[]> {
  return request(`/demo/manage/event-categories/${encodeURIComponent(key)}`,{method:"PATCH",body:JSON.stringify({en,cs})});
}

/** 256-bit invitation is sent in a header, never embedded in API query/log URLs. */
function inviteHeader(invite?:string|null):HeadersInit {
  return invite && /^[A-Za-z0-9_-]{43}$/.test(invite) ? {"X-Event-Invite":invite} : {};
}

export function getEvent(
  eventId: string | number,
  signal?: AbortSignal,
  invite?:string|null,
): Promise<TicketTreatEvent> {
  return request<TicketTreatEvent>(
    `/events/${encodeURIComponent(String(eventId))}`,
    {signal,headers:inviteHeader(invite)},
  );
}

export function createDemoGuest(payload: {
  first_name: string;
  last_name?: string | null;
  email?: string | null;
  telegram_id?: number | null;
  username?: string | null;
}): Promise<DemoGuest> {
  return request<DemoGuest>("/demo/guests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getDemoGuest(token: string): Promise<DemoGuest> {
  return request<DemoGuest>(
    `/demo/guests/${encodeURIComponent(token)}`,
  );
}

export function demoCheckout(
  eventId: number,
  guestToken: string,
  language: "en" | "cs" | "ru" | "uk" = "en",
  source = "direct",
  invite?:string|null,
): Promise<DemoCheckoutResponse> {
  return request<DemoCheckoutResponse>(
    signedIdentityAvailable()? `/demo/me/events/${eventId}/checkout` : `/demo/events/${eventId}/checkout`,
    {
      method: "POST",headers:inviteHeader(invite),
      body: JSON.stringify(signedIdentityAvailable()?{language,source}:{guest_token:guestToken,language,source}),
    },
  );
}

export function joinWaitlist(
  eventId: number,
  guestToken: string,
  invite?:string|null,
): Promise<{status: string; position?: number}> {
  return request(signedIdentityAvailable()? `/demo/me/events/${eventId}/waitlist` : `/demo/events/${eventId}/waitlist`, {
    method: "POST",headers:inviteHeader(invite),
    body: JSON.stringify(signedIdentityAvailable()?{}:{guest_token:guestToken}),
  });
}

export function getDemoTickets(
  guestToken: string,
): Promise<DemoTicket[]> {
  return request<DemoTicket[]>(
    signedIdentityAvailable()?"/demo/me/tickets":`/demo/guests/${encodeURIComponent(guestToken)}/tickets`,
  );
}

export function getDemoTicket(
  guestToken: string,
  ticketId: string | number,
): Promise<DemoTicket> {
  return request<DemoTicket>(
    signedIdentityAvailable()?`/demo/me/tickets/${ticketId}`:`/demo/guests/${encodeURIComponent(guestToken)}/tickets/${ticketId}`,
  );
}

export function cancelDemoTicket(
  guestToken: string,
  ticketId: number,
): Promise<{status: string; ticket: DemoTicket}> {
  return request(
    signedIdentityAvailable()?`/demo/me/tickets/${ticketId}`:`/demo/guests/${encodeURIComponent(guestToken)}/tickets/${ticketId}`,
    {method: "DELETE"},
  );
}

export function getAdminEventTickets(
  eventId: number,
  adminKey: string,
): Promise<AdminEventTickets> {
  return request<AdminEventTickets>(
    `/demo/admin/events/${eventId}/tickets`,
    {headers: {"X-Demo-Admin-Key": adminKey}},
  );
}

export function adminCheckIn(
  qrToken: string,
  adminKey: string,
): Promise<{status: string; ticket: DemoTicket}> {
  return request(
    `/demo/admin/check-in/${encodeURIComponent(qrToken)}`,
    {
      method: "POST",
      headers: {"X-Demo-Admin-Key": adminKey},
    },
  );
}

export function createEvent(payload: Record<string, unknown>, adminKey: string) {
  return request<TicketTreatEvent>("/demo/admin/events", {
    method: "POST",
    headers: {"X-Demo-Admin-Key": adminKey},
    body: JSON.stringify(payload),
  });
}

/** Validate admin access on the server, not just in browser storage. */
export function verifyDemoAdminKey(adminKey: string): Promise<{authenticated: boolean}> {
  return request<{authenticated: boolean}>("/demo/admin/verify", {
    headers: {"X-Demo-Admin-Key": adminKey},
  });
}

export type WebRegistration = {
  email: string;
  /** One-time email code independently proved by the recipient. */
  email_code?: string;
  password: string;
  first_name: string;
  last_name: string;
  phone?: string | null;
  instagram?: string | null;
  contact_preference: string;
  guest_token?: string | null;
  account_role?: "participant" | "organizer";
  country_code: string;
  city: string;
  language?: "en" | "cs" | "ru" | "uk";
};

export async function signupWebAccount(payload: WebRegistration): Promise<WebAuthResult> {
  return request<WebAuthResult>("/demo/auth/signup", {
    method: "POST", body: JSON.stringify(payload),
  });
}

export async function loginWebAccount(email: string, password: string): Promise<WebAuthResult> {
  return request<WebAuthResult>("/demo/auth/login", {
    method: "POST", body: JSON.stringify({email, password}),
  });
}

export async function getWebProfile(token: string): Promise<WebProfile> {
  return request<WebProfile>("/demo/auth/me", {
    headers: {Authorization: `Bearer ${token}`},
  });
}

export async function updateWebProfile(
  token: string, payload: Record<string, unknown>,
): Promise<WebProfile> {
  return request<WebProfile>("/demo/auth/me", {
    method: "PATCH",
    headers: {Authorization: `Bearer ${token}`},
    body: JSON.stringify(payload),
  });
}

export async function logoutWebAccount(token: string): Promise<void> {
  await request<{status: string}>("/demo/auth/logout", {
    method: "POST",
    headers: {Authorization: `Bearer ${token}`},
  });
}

export async function downloadEventParticipantsCsv(eventId: number, adminKey: string): Promise<void> {
  const response = await fetch(
    `${API_URL}/demo/admin/events/${encodeURIComponent(String(eventId))}/participants.csv`,
    {headers: {"X-Demo-Admin-Key": adminKey}, cache: "no-store"},
  );
  if (!response.ok) {
    throw new Error(response.status === 401 ? "Неверный ключ администратора." : `CSV export failed (HTTP ${response.status})`);
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = `tickettreat-event-${eventId}-participants.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 120_000);
  }
}


export function getPublicOrganizers():Promise<import("@/lib/types").OrganizerPublicSummary[]> {
  return request("/demo/public/organizers");
}
export function getPublicOrganizer(slug:string):Promise<import("@/lib/types").OrganizerPublicDetail> {
  return request(`/demo/public/organizers/${encodeURIComponent(slug)}`);
}
export function getOwnOrganizerProfile():Promise<import("@/lib/types").EditableOrganizerProfile> {
  return request("/demo/manage/organizer-profile");
}
export type OrganizerTelegramSettings = {
  telegram_linked:boolean;
  bot_configured:boolean;
  registrations:boolean;
  cancellations:boolean;
  waitlist:boolean;
  messages:boolean;
};
export function getOrganizerTelegramSettings():Promise<OrganizerTelegramSettings> {
  return request("/demo/manage/telegram-notifications");
}
export function saveOrganizerTelegramSettings(settings:Pick<OrganizerTelegramSettings,
  "registrations"|"cancellations"|"waitlist"|"messages">):Promise<OrganizerTelegramSettings> {
  return request("/demo/manage/telegram-notifications",{method:"PUT",body:JSON.stringify(settings)});
}
export type OrganizerTeamData = {
  account_id:number;
  can_invite:boolean;
  members:Array<{account_id:number;email:string;name:string;status:"invited"|"active";notifications_enabled:boolean}>;
  teams:Array<{owner_account_id:number;organization:string;status:"invited"|"active";notifications_enabled:boolean;expires_at:string|null}>;
};
export function getOrganizerTeams():Promise<OrganizerTeamData> {
  return request("/demo/manage/teams");
}
export function inviteOrganizerMember(email:string):Promise<{status:string;account_id:number}> {
  return request("/demo/manage/teams/invitations",{method:"POST",body:JSON.stringify({email})});
}
export function acceptOrganizerInvitation(ownerId:number):Promise<{status:string}> {
  return request(`/demo/manage/teams/invitations/${ownerId}/accept`,{method:"POST"});
}
export function leaveOrganizerTeam(ownerId:number):Promise<{status:string}> {
  return request(`/demo/manage/teams/${ownerId}/leave`,{method:"POST"});
}
export function revokeOrganizerMember(memberId:number):Promise<{status:string}> {
  return request(`/demo/manage/teams/members/${memberId}`,{method:"DELETE"});
}
export function setOrganizerTeamNotifications(ownerId:number,enabled:boolean):Promise<{notifications_enabled:boolean}> {
  return request(`/demo/manage/teams/${ownerId}/notifications`,{method:"PUT",body:JSON.stringify({enabled})});
}
export function saveOwnOrganizerProfile(profile:Pick<import("@/lib/types").EditableOrganizerProfile,
  "slug"|"display_name"|"bio"|"city"|"website_url"|"instagram"|"published">):
  Promise<import("@/lib/types").EditableOrganizerProfile> {
  return request("/demo/manage/organizer-profile",{method:"PUT",body:JSON.stringify(profile)});
}
export function uploadOrganizerImage(kind:"logo"|"cover",data_url:string):
  Promise<import("@/lib/types").EditableOrganizerProfile> {
  return request(`/demo/manage/organizer-profile/media/${kind}`,{
    method:"PUT",body:JSON.stringify({data_url})
  });
}
export function deleteOrganizerImage(kind:"logo"|"cover"):
  Promise<import("@/lib/types").EditableOrganizerProfile> {
  return request(`/demo/manage/organizer-profile/media/${kind}`,{method:"DELETE"});
}

/** Every manage route requires a logged-in account, not the old shared key. */
function accountHeaders(token: string): HeadersInit {
  return {Authorization: `Bearer ${token}`};
}

export function getManageMe(token: string): Promise<import("@/lib/types").ManageIdentity> {
  return request("/demo/manage/me", {headers:accountHeaders(token)});
}
export function getManageEvents(token: string): Promise<import("@/lib/types").ManageEvent[]> {
  return request("/demo/manage/events", {headers:accountHeaders(token)});
}
export function getManageEvent(id: number, token: string): Promise<import("@/lib/types").ManageEvent> {
  return request(`/demo/manage/events/${id}`, {headers:accountHeaders(token)});
}
export function addManageEvent(token: string, payload: Record<string, unknown>): Promise<import("@/lib/types").ManageEvent> {
  return request("/demo/manage/events", {method:"POST",headers:accountHeaders(token),body:JSON.stringify(payload)});
}
export function setManageVisibility(token:string,eventId:number,visibility:"public"|"link_only"):
  Promise<import("@/lib/types").ManageEvent>{
  return request(`/demo/manage/events/${eventId}/visibility`,{
    method:"PUT",headers:accountHeaders(token),body:JSON.stringify({visibility})
  });
}
export function setManagePublication(token:string,eventId:number,payload:{status:"draft"|"scheduled"|"published";publish_at?:string}):
  Promise<import("@/lib/types").ManageEvent>{
  return request(`/demo/manage/events/${eventId}/publication`,{
    method:"PUT",headers:accountHeaders(token),body:JSON.stringify(payload)
  });
}
export function duplicateManageEvent(token:string,eventId:number,startsAt?:string):
  Promise<import("@/lib/types").ManageEvent>{
  return request(`/demo/manage/events/${eventId}/duplicate`,{
    method:"POST",headers:accountHeaders(token),
    body:JSON.stringify(startsAt?{starts_at:startsAt}:{})
  });
}
export function editManageEvent(token: string, eventId: number, payload: Record<string,unknown>): Promise<import("@/lib/types").ManageEvent> {
  return request(`/demo/manage/events/${eventId}`, {method:"PATCH",headers:accountHeaders(token),body:JSON.stringify(payload)});
}
/** Permanently remove an owned event without guest/booking/notification history. Server enforces eligibility. */
export function deleteManageEvent(token:string,eventId:number):
  Promise<{status:"deleted";event_id:number}>{
  return request(`/demo/manage/events/${eventId}`,{
    method:"DELETE",headers:accountHeaders(token)
  });
}
export function cancelManageEvent(token: string, eventId: number, reason: string): Promise<import("@/lib/types").ManageEvent> {
  return request(`/demo/manage/events/${eventId}/cancel`,{method:"POST",headers:accountHeaders(token),body:JSON.stringify({reason})});
}
export type EventEmailStatus = {
  email_enabled:boolean;
  verified_ticket_holders:number;
  message_states:Record<string,number>;
  scope:string;
  telegram_enabled:boolean;
  telegram_recipients:number;
  telegram_message_states:Record<string,number>;
};
export function getEventEmailStatus(token:string,eventId:number):Promise<EventEmailStatus> {
  return request(`/demo/manage/events/${eventId}/email-status`,{headers:accountHeaders(token)});
}
export function uploadManageGalleryPhoto(token:string,eventId:number,dataUrl:string):
  Promise<{id:number;url:string}> {
  return request(`/demo/manage/events/${eventId}/gallery`,{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({data_url:dataUrl})
  });
}
export function orderManageGallery(token:string,eventId:number,orderedIds:number[],coverId:number|null):Promise<{ordered_ids:number[];cover_id:number|null}>{
  return request(`/demo/manage/events/${eventId}/gallery/order`,{
    method:"PUT",headers:accountHeaders(token),
    body:JSON.stringify({ordered_ids:orderedIds,cover_id:coverId})
  });
}
export function deleteManageGalleryPhoto(token:string,eventId:number,imageId:number):
  Promise<{status:string}> {
  return request(`/demo/manage/events/${eventId}/gallery/${imageId}`,{
    method:"DELETE",headers:accountHeaders(token)
  });
}
export function deleteManageGalleryLink(token:string,eventId:number,url:string):Promise<{status:string}> {
  return request(`/demo/manage/events/${eventId}/gallery/remove-link`,{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({url})
  });
}
export function deleteManagePoster(token:string,eventId:number):Promise<{status:string}> {
  return request(`/demo/manage/events/${eventId}/poster`,{method:"DELETE",headers:accountHeaders(token)});
}
export function getManageParticipants(token:string, eventId:number): Promise<AdminEventTickets> {
  return request(`/demo/manage/events/${eventId}/participants`,{headers:accountHeaders(token)});
}
export type OrganizerParticipantRemoval = {
  status:"removed";event_id:number;ticket_id?:number;waitlist_id?:number;
  promoted_ticket_id:number|null;manual_payment_followup_required?:boolean;
};
/** Audited organizer/global-admin participant withdrawal; checked-in tickets are immutable. */
export function removeManageParticipant(token:string,eventId:number,ticketId:number,reason:string):
  Promise<OrganizerParticipantRemoval>{
  return request(`/demo/manage/events/${eventId}/participants/${ticketId}/remove`,{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({reason}),
  });
}
export function removeManageWaitlistGuest(token:string,eventId:number,entryId:number,reason:string):
  Promise<OrganizerParticipantRemoval>{
  return request(`/demo/manage/events/${eventId}/waitlist/${entryId}/remove`,{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({reason}),
  });
}
export function checkInManagedTicket(token:string, qrToken:string, eventId:number):Promise<{status:"checked_in"|"already_checked_in";ticket:DemoTicket}> {
  return request(`/demo/manage/check-in`,{method:"POST",headers:accountHeaders(token),body:JSON.stringify({qr_token:qrToken,event_id:eventId})});
}
export async function exportManageParticipantsCsv(token:string,eventId:number):Promise<void> {
  const r=await fetch(`${API_URL}/demo/manage/events/${eventId}/participants.csv`,{
    headers:accountHeaders(token),cache:"no-store"
  });
  if(!r.ok) throw new Error(r.status===403?"Access denied for this event":`Export failed (HTTP ${r.status})`);
  const data=await r.blob();
  const url=URL.createObjectURL(data);
  const anchor=document.createElement("a");anchor.href=url;
  anchor.download=`tickettreat-event-${eventId}-participants.csv`;
  document.body.appendChild(anchor);anchor.click();anchor.remove();
  window.setTimeout(()=>URL.revokeObjectURL(url),120000);
}
export function listManageOrganizers(token:string):Promise<import("@/lib/types").OrganizerIdentity[]> {
  return request("/demo/manage/organizers",{headers:accountHeaders(token)});
}
export function assignManageOwner(token:string,eventId:number,ownerAccountId:number):Promise<import("@/lib/types").ManageEvent> {
  return request(`/demo/manage/events/${eventId}/owner`,{method:"PUT",headers:accountHeaders(token),body:JSON.stringify({owner_account_id:ownerAccountId})});
}
export function getManageAudit(token:string,eventId:number):Promise<{action:string;details:string;actor_account_id:number;at:string}[]> {
  return request(`/demo/manage/events/${eventId}/audit`,{headers:accountHeaders(token)});
}

export type ManagedAccount = {
  account_id: number; email: string|null; name: string;
  role: "participant" | "organizer" | "global_admin";
  organizer_name?:string|null;
  team_memberships?:Array<{
    owner_account_id:number; organization:string; status:"active"|"invited";
  }>;
  merged_into_account_id?:number|null;
  banned:boolean; ban_reason?:string|null; banned_at?:string|null;
};
export function getManagedAccounts(token:string,includeMerged=false):Promise<ManagedAccount[]> {
  return request(`/demo/manage/accounts${includeMerged?"?include_merged=true":""}`,
    {headers:accountHeaders(token)});
}
export function setManagedAccountRole(token:string,accountId:number,role:"participant"|"organizer"):Promise<{account_id:number;role:string}> {
  return request(`/demo/manage/accounts/${accountId}/role`,{
    method:"PUT",headers:accountHeaders(token),body:JSON.stringify({role})
  });
}
/** Reversible global-admin-only account access moderation; server revokes all web sessions. */
export function banManagedAccount(token:string,accountId:number,reason:string):Promise<{account_id:number;banned:true;ban_reason:string;banned_at:string}> {
  return request(`/demo/manage/accounts/${accountId}/ban`,{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({reason})
  });
}
export function unbanManagedAccount(token:string,accountId:number):Promise<{account_id:number;banned:false}> {
  return request(`/demo/manage/accounts/${accountId}/ban`,{
    method:"DELETE",headers:accountHeaders(token)
  });
}
export type AccountBanHistory = {action:"ban"|"unban";reason:string;actor_account_id:number;created_at:string};
export function getAccountBanHistory(token:string,accountId:number):Promise<AccountBanHistory[]> {
  return request(`/demo/manage/accounts/${accountId}/ban-history`,{headers:accountHeaders(token)});
}

export type GlobalAdminDelegation = {account_id:number;email:string;granted_at:string};
export function getGlobalAdminDelegations(token:string):Promise<GlobalAdminDelegation[]> {
  return request("/demo/manage/global-admins",{headers:accountHeaders(token)});
}
export function grantGlobalAdmin(token:string,email:string):Promise<{account_id:number;role:string;mfa_setup_required:boolean}> {
  return request("/demo/manage/global-admins/grant",{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({email})
  });
}
export function revokeGlobalAdmin(token:string,accountId:number):Promise<{status:string}> {
  return request(`/demo/manage/global-admins/${accountId}`,{
    method:"DELETE",headers:accountHeaders(token)
  });
}

/** Recover a configured global-admin account; server verifies the recovery secret. */
export function claimWebGlobalAdmin(token: string, recoveryKey: string): Promise<{role:"global_admin";account_id:number}> {
  return request("/demo/auth/admin-claim", {
    method:"POST",
    headers:{Authorization:`Bearer ${token}`},
    body:JSON.stringify({recovery_key:recoveryKey}),
  });
}

/** Password rotation returns a new session and revokes every old one. */
export async function changeWebPassword(token: string, current_password: string, new_password: string): Promise<WebAuthResult> {
  return request<WebAuthResult>("/demo/auth/change-password", {
    method: "POST", headers: {Authorization: `Bearer ${token}`},
    body: JSON.stringify({current_password, new_password}),
  });
}

export async function logoutAllWebSessions(token: string): Promise<void> {
  await request<{status: string}>("/demo/auth/logout-all", {
    method: "POST", headers: {Authorization: `Bearer ${token}`},
  });
}

export async function getWebSessions(token: string): Promise<{sessions: {id: number; created_at: string; expires_at: string}[]}> {
  return request("/demo/auth/sessions", {headers: {Authorization: `Bearer ${token}`}});
}

/** Only signed Telegram WebApp.initData is accepted; never send initDataUnsafe.user. */
export function authenticateTelegram(initData: string): Promise<TelegramAuthResult> {
  return request<TelegramAuthResult>("/demo/telegram/auth", {
    method: "POST",
    body: JSON.stringify({init_data: initData}),
  });
}


/** Confirmation of an already authenticated website account. */
/** Bot-approved browser login uses separate browser-only cookie proof; the
 * Telegram Mini App never learns the website session or verifier. */
export function approveTelegramBrowserLogin(challenge:string,initData:string,pin:string):Promise<{status:"approved"}> {
  return request("/demo/auth/telegram/browser/claim",{
    method:"POST",body:JSON.stringify({challenge,init_data:initData,pin})
  });
}

/** Telegram-first identities can add an email after proving its ownership.
 * If the address already belongs to a website account, require two-proof linking. */
export function requestTelegramEmailAttach(token:string,email:string):Promise<{status:string}> {
  return request("/demo/auth/email/attach/request",{
    method:"POST",headers:{Authorization:`Bearer ${token}`},body:JSON.stringify({email})
  });
}
export function confirmTelegramEmailAttach(token:string,email:string,code:string):Promise<{email_verified:boolean}> {
  return request("/demo/auth/email/attach/confirm",{
    method:"POST",headers:{Authorization:`Bearer ${token}`},body:JSON.stringify({email,code})
  });
}

export function requestEmailVerification(token:string):Promise<{status:string}> {
  return request("/demo/auth/email/request-verification",{method:"POST",headers:{Authorization:`Bearer ${token}`}});
}
export function confirmAccountEmail(token:string,email:string,code:string):Promise<{email_verified:boolean}> {
  return request("/demo/auth/email/confirm",{method:"POST",headers:{Authorization:`Bearer ${token}`},body:JSON.stringify({email,code})});
}
/** Returns generic response, never leaks whether an address exists. */
export function requestPasswordReset(email:string):Promise<{status:string}> {
  return request("/demo/auth/password/forgot",{method:"POST",body:JSON.stringify({email})});
}
export function confirmPasswordReset(email:string,code:string,newPassword:string):Promise<{status:string}> {
  return request("/demo/auth/password/reset",{method:"POST",body:JSON.stringify({email,code,new_password:newPassword})});
}

export function exportAccountData(token:string):Promise<unknown> {
  return request("/demo/auth/export",{headers:{Authorization:`Bearer ${token}`}});
}

export function linkTelegramToWebsite(token:string,initData:string):Promise<{linked:boolean;already_linked:boolean;migrated_tickets?:number}> {
  return request("/demo/telegram/link",{
    method:"POST",headers:{Authorization:`Bearer ${token}`},
    body:JSON.stringify({init_data:initData})
  });
}

export type TelegramLinkStart = {challenge:string; bot_link:string; expires_in_seconds:number};
export function startTelegramAccountLink(token:string):Promise<TelegramLinkStart> {
  return request("/demo/telegram/link/start",{
    method:"POST",headers:{Authorization:`Bearer ${token}`}
  });
}
export function getTelegramAccountLinkStatus(token:string, challenge:string):Promise<{status:string;linked:boolean}> {
  return request(`/demo/telegram/link/status?challenge=${encodeURIComponent(challenge)}`,{
    headers:{Authorization:`Bearer ${token}`}
  });
}
/** This endpoint takes ONLY Telegram-signed initData and a short-lived browser link code. */
export function claimTelegramAccountLink(challenge:string,initData:string):Promise<{linked:boolean;already_linked:boolean;migrated_tickets?:number;legacy_unresolved?:number}> {
  return request("/demo/telegram/link/claim",{
    method:"POST",body:JSON.stringify({challenge,init_data:initData})
  });
}

export type BookingConfig = {demo_payment_mode:boolean;real_money_charged:boolean;verified_accounts_required:boolean};
export type PaidReservation = {
  id:number;event_id:number;status:"pending"|"confirmed"|"expired"|"declined";
  created_at:string;expires_at:string;confirmed_at:string|null;
  guest?:{first_name:string;last_name:string|null;email:string|null};
};
export type PaidReservationStatus = {status:PaidReservation["status"]|"not_joined";
  reservation:PaidReservation|null;payment_instructions:string|null;};
export function requestPaidReservation(eventId:number,language:"en"|"cs"|"ru"|"uk",source="direct",invite?:string|null):
  Promise<{reservation:PaidReservation;payment_instructions:string|null}>{
  return request(`/demo/me/events/${eventId}/paid-reservations`,{
    method:"POST",headers:inviteHeader(invite),body:JSON.stringify({language,source}),
  });
}
export function getOwnPaidReservation(eventId:number):Promise<PaidReservationStatus>{
  return request(`/demo/me/events/${eventId}/paid-reservations`);
}
export type StripeCheckoutStatus = {
  status:"not_started"|"creating"|"open"|"paid"|"refunded"|"expired"|"failed"|"needs_review";
  expires_at:string|null;
  ticket_id:number|null;
  available:boolean;
  unavailable_reason?:string|null;
  seller?:{legal_name:string;ico:string;address:string;claims_email:string};
  purchase_offer?:{quote_sha256:string;release:{version:string;terms:{cs:{body:string;sha256:string};en:{body:string;sha256:string}};test_only:boolean};event:{event_id:number;title:string;location:string;starts_at:string};seller:{legal_name:string;ico:string;address:string;claims_email:string};amount_minor:number;currency:string};
};
export function getStripeCheckoutStatus(eventId:number,invite?:string|null):Promise<StripeCheckoutStatus>{
  return request(`/demo/me/events/${eventId}/stripe-checkout`,{headers:inviteHeader(invite)});
}
export function createStripeCheckout(eventId:number,language:"en"|"cs"|"ru"|"uk",source:string,invite?:string|null,termsQuote?:string):
  Promise<{status:string;client_secret:string;connected_account:string;publishable_key:string;expires_at:string}>{
  return request(`/demo/me/events/${eventId}/stripe-checkout`,{
    method:"POST",headers:inviteHeader(invite),body:JSON.stringify({language,source,...(termsQuote?{terms_quote_sha256:termsQuote,confirm_purchase_terms:true}:{})}),
  });
}
export function createStripeOrganizerSession():Promise<{client_secret:string;publishable_key:string}>{
  return request("/demo/manage/finance/stripe-embedded-session",{method:"POST",body:"{}"});
}
export function createStripeOrganizerAccount(data:{country:"CZ";entity_type:"individual"|"company";
  dashboard:"express"|"full";mfa_code:string}):Promise<{connected:boolean;onboarding_required:boolean}>{
  return request("/demo/manage/finance/stripe-connect",{
    method:"POST",body:JSON.stringify(data),
  });
}
export function refreshStripeOrganizerCapabilities():Promise<{stripe_ready:boolean;legal_details_verified:boolean}>{
  return request("/demo/manage/finance/stripe-refresh",{method:"POST",body:"{}"});
}
export function getManagePaidReservations(token:string,eventId:number):Promise<{reservations:PaidReservation[]}>{
  return request(`/demo/manage/events/${eventId}/paid-reservations`,{headers:accountHeaders(token)});
}
export function decidePaidReservation(token:string,eventId:number,reservationId:number,
  action:"confirm"|"decline"):Promise<{status:string;ticket_id?:number}>{
  return request(`/demo/manage/events/${eventId}/paid-reservations/${reservationId}/${action}`,{
    method:"POST",headers:accountHeaders(token)
  });
}

export function getBookingConfig():Promise<BookingConfig> {
  return request("/demo/config");
}

export type PrivacyRequestStatus = {
  status: "none" | "pending" | "withdrawn" | "completed";
  requested_at: string | null;
  updated_at: string | null;
  response_due_at: string | null;
  note: string;
};
export function getPrivacyRequest(): Promise<PrivacyRequestStatus> {
  return request("/demo/auth/privacy-request");
}
export function submitPrivacyRequest(password: string): Promise<{status:string;message:string}> {
  return request("/demo/auth/privacy-request", {
    method:"POST", body:JSON.stringify({current_password:password}),
  });
}
export function withdrawPrivacyRequest(): Promise<{status:string}> {
  return request("/demo/auth/privacy-request",{method:"DELETE"});
}

export type MFAStatus = {enabled:boolean;elevated:boolean;needs_setup:boolean;team_access?:boolean;organizer_devices_available?:boolean};
export type MFAStart = {secret:string;otpauth_url:string};
export function getMFAStatus():Promise<MFAStatus> {
  return request("/demo/auth/mfa/status");
}
export function startMFA(password:string):Promise<MFAStart> {
  return request("/demo/auth/mfa/start",{method:"POST",body:JSON.stringify({current_password:password})});
}
export function confirmMFA(code:string):Promise<MFAStatus> {
  return request("/demo/auth/mfa/confirm",{method:"POST",body:JSON.stringify({code})});
}
export function elevateMFA(code:string):Promise<MFAStatus> {
  return request("/demo/auth/mfa/elevate",{method:"POST",body:JSON.stringify({code})});
}
export type MFADeviceList = {
  devices:{id:string;label:string;created_at:string}[];
  maximum:number;
};
export type MFADeviceEnrollment = MFAStart & {device_id:number};
export function getMFADevices():Promise<MFADeviceList>{
  return request("/demo/auth/mfa/devices");
}
export function startMFADevice(label:string,password:string,existingCode:string):Promise<MFADeviceEnrollment>{
  return request("/demo/auth/mfa/devices/start",{method:"POST",body:JSON.stringify({label,current_password:password,existing_code:existingCode})});
}
export function confirmMFADevice(deviceId:number,code:string):Promise<MFADeviceList>{
  return request("/demo/auth/mfa/devices/confirm",{method:"POST",body:JSON.stringify({device_id:deviceId,code})});
}
export function removeMFADevice(device:string,password:string,otherCode:string):Promise<MFADeviceList>{
  return request("/demo/auth/mfa/devices/remove",{method:"POST",body:JSON.stringify({device,current_password:password,other_device_code:otherCode})});
}

export type PendingErasure = {request_id:number;account_id:number;email:string;created_at:string;response_due_at:string;age_days:number;reminder_due:boolean;overdue:boolean};
export function listErasureRequests():Promise<PendingErasure[]> {
  return request("/demo/manage/privacy-requests");
}
export function fulfillErasureRequest(requestId:number,justification:string):Promise<{status:string;account_id:number}> {
  return request(`/demo/manage/privacy-requests/${requestId}/fulfill`,{
    method:"POST",body:JSON.stringify({confirmation:"ERASE",justification}),
  });
}

export type OrganizerApplicationDetails = {project_name:string;organizer_type:string;website:string;description:string;city:string;ticket_type:string;truthful:boolean;language:"cs"|"en"};
export type OrganizerApplicationField = "project_name"|"organizer_type"|"website"|"description"|"city"|"ticket_type";
export type OrganizerFormatCategory = "community"|"themed"|"music_themed"|"borderline"|"excluded"|"unknown";
export type OrganizerReasonCode = "format"|"verification"|"compliance";
export type OrganizerReviewDecision = {format_category:OrganizerFormatCategory;reason_code:OrganizerReasonCode|null;reason:string;language:"cs"|"en";policy_version?:string};
export type OrganizerDecisionPayload = OrganizerReviewDecision & {approve:boolean;revision:string};
export type OrganizerApplicationStatus = {status:string;role:string;legacy?:boolean;details?:OrganizerApplicationDetails|null;requested_fields?:OrganizerApplicationField[];decision?:OrganizerReviewDecision|null;revision?:string|null};
export type PendingOrganizer = {account_id:number;email:string;created_at:string;status?:string;legacy?:boolean;details?:OrganizerApplicationDetails|null;requested_fields?:OrganizerApplicationField[];revision?:string|null;review_proposal?:{reviewer_id:number;decision:OrganizerReviewDecision}|null;can_confirm_review?:boolean};
export function getOrganizerApplication():Promise<OrganizerApplicationStatus>{
  return request("/demo/auth/organizer-application");
}
export function applyAsOrganizer(details?:OrganizerApplicationDetails):Promise<{status:string}>{
  return request("/demo/auth/organizer-application",{method:"POST",...(details?{body:JSON.stringify(details)}:{})});
}
export function requestOrganizerInformation(accountId:number,fields:OrganizerApplicationField[]):Promise<{status:string}>{
  return request(`/demo/manage/organizer-applications/${accountId}/request-information`,{method:"POST",body:JSON.stringify({fields})});
}
export function listOrganizerApplications():Promise<PendingOrganizer[]>{
  return request("/demo/manage/organizer-applications");
}
export function decideOrganizer(accountId:number,decision:OrganizerDecisionPayload):Promise<{status:string}>{
  return request(`/demo/manage/organizer-applications/${accountId}/decision`,{
    method:"POST",body:JSON.stringify(decision),
  });
}

export function requestQuickSignup(email:string,firstName:string,privacyAccepted:boolean):Promise<{status:string}>{
  return request("/demo/auth/quick/request",{
    method:"POST",body:JSON.stringify({email,first_name:firstName,privacy_accepted:privacyAccepted,privacy_version:"2026-10"})
  });
}
export function confirmQuickSignup(email:string,code:string):Promise<WebAuthResult>{
  return request("/demo/auth/quick/confirm",{
    method:"POST",body:JSON.stringify({email,code})
  });
}
export function requestMagicLogin(email:string):Promise<{status:string}>{
  return request("/demo/auth/magic/request",{method:"POST",body:JSON.stringify({email})});
}
export function confirmMagicLogin(email:string,code:string):Promise<WebAuthResult>{
  return request("/demo/auth/magic/confirm",
    {method:"POST",body:JSON.stringify({email,code})});
}

export function sendEventAnnouncement(token:string,id:number,payload:{category:"access"|"logistics"|"schedule";message:string}):
 Promise<{status:string;eligible_notification_deliveries:number}>{
  return request(`/demo/manage/events/${id}/announcement`,{method:"POST",headers:accountHeaders(token),
    body:JSON.stringify(payload)});
}
/** Privacy-preserving overview for organizer-owned (or admin-managed) events. */
export type OrganizerAnalyticsEvent = {
  event_id:number; title:string; starts_at:string|null; capacity:number|null;
  reserved_places:number; occupancy_percent:number|null; available_places:number|null;
  active_qr:number; checked_in_qr:number; qr_checkin_percent:number|null;
  legacy_registrations:number;waitlist:number;pending_payment:number;
  pending_payment_24h:number;cancelled_tickets:number;event_finished:boolean;
  upcoming:boolean;is_cancelled:boolean;publication:string;
  channels:{source:string;registrations:number;checked_in:number}[];
};
export type OrganizerAnalytics = {
  summary:{
    events:number;upcoming:number;completed:number;capacity:number;
    reserved_places:number;active_qr:number;checked_in_qr:number;
    waitlist:number;pending_payment:number;pending_payment_24h:number;
    cancelled_tickets:number;legacy_registrations?:number;
    occupancy_percent:number|null;qr_checkin_percent:number|null;
  };
  events:OrganizerAnalyticsEvent[];
  audience:{visitors:number;first_time:number;returning:number;loyal:number;
    active_30d:number;inactive_90d:number;repeat_percent:number|null};
  channels:{source:string;registrations:number;checked_in:number}[];
  daily_bookings:{date:string;count:number}[];
  truncated:boolean;limitations:string[];
};
export function getOrganizerAnalytics():Promise<OrganizerAnalytics>{
  return request("/demo/manage/analytics/overview");
}

/** Organizer-owned read-only performance metrics. */
export type PilotInsights = {
  event_id:number; capacity:number|null; registered:number;
  active_qr_tickets:number; checked_in:number; awaiting_checkin:number;event_finished:boolean;
  waitlist:number; cancelled_tickets:number; no_show:number|null;
  occupancy_percent:number|null; attendance_percent:number|null;
  daily_bookings:{date:string;count:number}[];channels:{source:string;registrations:number}[];limitations:string[];
};
export type PilotSettings = {signup_cutoff_minutes:number;reminder_minutes:number[];reminder_text?:string;waitlist_offer_minutes:number;event_duration_minutes:number};
export type CheckinStaff = {account_id:number;email:string;granted_at:string};
export type CheckinAccess = {
  events:{id:number;title:string;starts_at:string|null;location:string|null}[];
  can_scan_all:boolean;
};
export function getCheckinAccess(token:string):Promise<CheckinAccess>{
  return request("/demo/pilot/check-in-access",{headers:accountHeaders(token)});
}
export function getPilotInsights(token:string,id:number):Promise<PilotInsights>{
  return request(`/demo/manage/events/${id}/insights`,{headers:accountHeaders(token)});
}
export function getPilotSettings(token:string,id:number):Promise<PilotSettings>{
  return request(`/demo/manage/events/${id}/pilot-settings`,{headers:accountHeaders(token)});
}
export function updatePilotSettings(token:string,id:number,settings:PilotSettings):Promise<PilotSettings>{
  return request(`/demo/manage/events/${id}/pilot-settings`,
    {method:"PUT",headers:accountHeaders(token),body:JSON.stringify(settings)});
}
export function getPilotStaff(token:string,id:number):Promise<CheckinStaff[]>{
  return request(`/demo/manage/events/${id}/checkin-staff`,{headers:accountHeaders(token)});
}
export function grantPilotStaff(token:string,id:number,email:string):Promise<{account_id:number;status:string;queued_channels?:string[]}>{
  return request(`/demo/manage/events/${id}/checkin-staff`,
    {method:"POST",headers:accountHeaders(token),body:JSON.stringify({email})});
}
export function notifyPilotStaff(token:string,id:number,accountId:number):Promise<{status:string;queued_channels:string[]}>{
  return request(`/demo/manage/events/${id}/checkin-staff/${accountId}/notify`,
    {method:"POST",headers:accountHeaders(token),body:JSON.stringify({})});
}
export function revokePilotStaff(token:string,id:number,accountId:number):Promise<{status:string}>{
  return request(`/demo/manage/events/${id}/checkin-staff/${accountId}`,
    {method:"DELETE",headers:accountHeaders(token)});
}
export function checkInByList(token:string,eventId:number,ticketId:number):Promise<{status:"checked_in"|"already_checked_in";ticket:DemoTicket}>{
  return request(`/demo/manage/events/${eventId}/check-in-by-list/${ticketId}`,
    {method:"POST",headers:accountHeaders(token),body:JSON.stringify({})});
}
export function scanPilotTicket(token:string,qrToken:string,eventId?:number|null):Promise<{status:"checked_in"|"already_checked_in";ticket:DemoTicket}>{
  return request("/demo/pilot/check-in",{method:"POST",headers:accountHeaders(token),
    body:JSON.stringify({qr_token:qrToken,event_id:eventId??null})});
}
export type OrganizerReward = {
  id:number; owner_account_id:number;title:string;description:string;
  kind:"badge"|"recognition"|"perk";active:boolean;created_at:string|null;
};
export type OrganizerRewardGrant = {
  id:number;reward_id:number;title:string;description:string;
  kind:"badge"|"recognition"|"perk";ticket_id:number;event_id:number;
  event_title:string|null;event_starts_at?:string|null;
  guest_name:string|null;note:string;
  granted_at:string|null;revoked_at:string|null;
};
export type OrganizerRewardsDashboard = {
  events:{id:number;title:string;starts_at:string|null;owner_account_id:number}[];
  rewards:OrganizerReward[];
  attendees:{ticket_id:number;guest_id:number;guest_name:string;event_id:number;
    event_title:string;owner_account_id:number;checked_in_at:string}[];
  grants:OrganizerRewardGrant[];
};
export function getOrganizerRewards():Promise<OrganizerRewardsDashboard>{
  return request("/demo/manage/rewards");
}
export function createOrganizerReward(data:{event_id:number;title:string;description:string;
  kind:"badge"|"recognition"|"perk"}):Promise<OrganizerReward>{
  return request("/demo/manage/rewards",{method:"POST",body:JSON.stringify(data)});
}
export function updateOrganizerReward(rewardId:number,data:{title:string;description:string;
  kind:"badge"|"recognition"|"perk";active:boolean}):Promise<OrganizerReward>{
  return request(`/demo/manage/rewards/${rewardId}`,{method:"PATCH",body:JSON.stringify(data)});
}
export function grantOrganizerReward(rewardId:number,ticketId:number,note:string):Promise<OrganizerRewardGrant>{
  return request(`/demo/manage/rewards/${rewardId}/grants`,{
    method:"POST",body:JSON.stringify({ticket_id:ticketId,note}),
  });
}
export function revokeOrganizerReward(grantId:number):Promise<{status:"revoked";grant_id:number}>{
  return request(`/demo/manage/rewards/grants/${grantId}/revoke`,{method:"POST"});
}
export type ManualVisitAward = {
  id:number; reward_id:number;title:string;description:string;
  kind:"badge"|"recognition"|"perk"; ticket_id:number;event_id:number;
  event_title:string|null;note:string;granted_at:string|null;
};
export type LoyaltyTier = "newcomer"|"regular"|"insider"|"vip";
export type LoyaltyStudio = {
  organizer_id:number;organizer_name:string;
  season_visits:number;lifetime_visits:number;
  tier:LoyaltyTier;promotional_vip?:boolean;threshold:number;next_threshold:number|null;
  remaining:number;progress_percent:number;
  perks:{key:string;required_visits:number;available:boolean;operational:boolean}[];
  tier_rewards?:OrganizerTierBenefit[];
};
export type OrganizerTierBenefit = {
  tier:"newcomer"|"regular"|"insider"|"vip";required_visits:number;
  key:string;label_en:string;label_cs:string;description_en:string;description_cs:string;operational:boolean;
  enabled:boolean;editable_enabled:boolean;
};
export type OrganizerLoyaltyTiers = {organizers:{owner_account_id:number;name:string;tiers:OrganizerTierBenefit[]}[]};
export function getOrganizerLoyaltyTiers():Promise<OrganizerLoyaltyTiers>{
  return request("/demo/manage/loyalty/tiers");
}
export function updateOrganizerLoyaltyTier(ownerId:number,tier:OrganizerTierBenefit["tier"],
  settings:{label_en:string;label_cs:string;description_en:string;description_cs:string;priority_enabled?:boolean}):Promise<OrganizerTierBenefit>{
  return request(`/demo/manage/loyalty/tiers/${ownerId}/${tier}`,{
    method:"PUT",body:JSON.stringify(settings),
  });
}
export type LoyaltyPassport = {
  season:string;season_starts_at:string;season_ends_at:string;
  scope:"per_organizer";total_lifetime_visits:number;studios:LoyaltyStudio[];
  awards?:ManualVisitAward[];
  campaign_perks?:Promotion[];
};
export function getMyLoyalty():Promise<LoyaltyPassport>{
  return request("/demo/me/loyalty");
}
export type AttendanceHistory = {visit_count:number;limited_to:number;
  history:{event_id:number;title:string;checked_in_at:string;location:string|null}[]};
export type WaitlistOfferStatus = {status:string;expires_at:string|null;position:number|null};
export function getWaitlistOfferStatus(eventId:number):Promise<WaitlistOfferStatus>{
  return request(`/demo/me/events/${eventId}/waitlist/status`);
}
export function claimWaitlistOffer(eventId:number,language:string,invite?:string|null):Promise<DemoCheckoutResponse>{
  return request(`/demo/me/events/${eventId}/waitlist/claim`,{
    method:"POST",headers:inviteHeader(invite),body:JSON.stringify({language})
  });
}
export function declineWaitlistOffer(eventId:number):Promise<{status:string}>{
  return request(`/demo/me/events/${eventId}/waitlist/decline`,{
    method:"POST",body:JSON.stringify({})
  });
}
export function getMyAttendance():Promise<AttendanceHistory>{
  return request("/demo/me/attendance");
}

export type BroadcastAudience = {
  scope:"global"|"event";event_id:number|null;role:"global_admin"|"organizer"|"participant";
  email_recipients:number;telegram_recipients:number;
  email_available:boolean;telegram_available:boolean;service_only:true;
};
export type BroadcastHistory = {
  id:number;scope:"global"|"event";event_id:number|null;
  subject:string;created_at:string;email_count:number;telegram_count:number;
  emails:Record<string,number>;telegram:Record<string,number>;
};
export type BroadcastDraft = {scope:"global"|"event";event_id:number|null};
export type BroadcastSend = BroadcastDraft & {
  request_id:string;subject:string;message:string;image_url:string|null;
  expected_email_recipients:number;expected_telegram_recipients:number;
  confirm:"SEND";service_only:true;
};
export function uploadBroadcastImage(token:string,dataUrl:string):Promise<{image_url:string}> {
  return request("/demo/manage/broadcasts/media",{
    method:"POST",headers:accountHeaders(token),body:JSON.stringify({data_url:dataUrl})
  });
}
export function previewBroadcast(token:string,draft:BroadcastDraft):Promise<BroadcastAudience> {
  return request("/demo/manage/broadcasts/preview",{method:"POST",headers:accountHeaders(token),body:JSON.stringify(draft)});
}
export function sendBroadcast(token:string,payload:BroadcastSend):Promise<BroadcastHistory> {
  return request("/demo/manage/broadcasts",{method:"POST",headers:accountHeaders(token),body:JSON.stringify(payload)});
}
export function getBroadcastHistory(token:string):Promise<BroadcastHistory[]> {
  return request("/demo/manage/broadcasts",{headers:accountHeaders(token)});
}

/** Wallet passes are available only after Apple Pass Type credentials are configured. */
export function getWalletStatus():Promise<{enabled:boolean}>{
  return request("/demo/wallet/status");
}
/** Global email transport readiness, without exposing account existence. */
export function getMailStatus():Promise<{available:boolean}>{
  return request("/demo/auth/email/status");
}

/** Support: website account owns its tickets; only global admins can read the inbox. */
export type SupportTicket={
  id:number;subject:string;category:string;status:"open"|"answered"|"closed";
  created_at:string;updated_at:string;last_customer_at:string;
  unread?:boolean;customer?:{name:string;email:string|null};
};
export type SupportMessage={
  id:number;role:"customer"|"admin";body:string;created_at:string;
  email_status?:"pending"|"sent"|"failed"|"skipped"|"not_queued";
};
export type SupportThread={ticket:SupportTicket;messages:SupportMessage[]};
export type SupportSummary={unread:number;open:number;answered:number};
export function createSupportTicket(category:string,subject:string,body:string):
  Promise<{id:number;status:string}>{
  return request("/demo/support/tickets",{method:"POST",body:JSON.stringify({category,subject,body})});
}
export function listMySupportTickets():Promise<{tickets:SupportTicket[]}>{
  return request("/demo/support/tickets");
}
export function getMySupportTicket(id:number):Promise<SupportThread>{
  return request(`/demo/support/tickets/${id}`);
}
export function replyMySupportTicket(id:number,body:string):Promise<{status:string}>{
  return request(`/demo/support/tickets/${id}/messages`,{method:"POST",body:JSON.stringify({body})});
}
export type AdminTelegramAlertsStatus = {
  configured:boolean;linked_admin_count:number;self_linked:boolean;
};
export function getAdminTelegramAlertsStatus():Promise<AdminTelegramAlertsStatus>{
  return request("/demo/manage/admin-telegram-alerts/status");
}
export function getSupportSummary():Promise<SupportSummary>{
  return request("/demo/manage/support/summary");
}
export function listAdminSupportTickets(status:"all"|"open"|"answered"|"closed"="all"):
  Promise<{tickets:SupportTicket[]}>{
  return request(`/demo/manage/support/tickets?status=${status}`);
}
export function getAdminSupportTicket(id:number):Promise<SupportThread>{
  return request(`/demo/manage/support/tickets/${id}`);
}
export function markSupportRead(id:number):Promise<{status:string}>{
  return request(`/demo/manage/support/tickets/${id}/read`,{method:"POST"});
}
export function replyAdminSupportTicket(id:number,body:string):
  Promise<{id:number;status:string;email_status:string}>{
  return request(`/demo/manage/support/tickets/${id}/reply`,{method:"POST",body:JSON.stringify({body})});
}
export function closeAdminSupportTicket(id:number):Promise<{status:string}>{
  return request(`/demo/manage/support/tickets/${id}/close`,{method:"POST"});
}

/** Server-authorized organizer marketing campaigns; client never determines eligibility. */
export type PromotionTrigger = "account_signup"|"event_booking"|"instagram_follow";
export type PromotionReward = "vip_perk"|"badge"|"other";
export type PromotionStatus = "draft"|"active"|"paused";
export type Promotion = {
  id:number;organizer_id:number;organizer_name:string;
  title:string;description:string;trigger:PromotionTrigger;event_id:number|null;
  reward_kind:PromotionReward;reward_title:string;reward_details:string;
  instagram_url:string;starts_at:string;ends_at:string;benefit_expires_at:string|null;
  status?:PromotionStatus;is_live?:boolean;created_at?:string;anchor_event_id?:number;
  created_by?:number;eligible_count?:number;
  claims?:Partial<Record<"pending"|"approved"|"rejected",number>>;
  participation?:"earned"|"not_eligible"|"pending"|"approved"|"rejected";
};
export type PromotionEvent = {
  id:number;title:string;starts_at:string|null;
  organizer_name:string;owner_account_id:number;
};
export type PromotionPayload = {
  anchor_event_id:number;event_id:number|null;
  title:string;description:string;trigger:PromotionTrigger;reward_kind:PromotionReward;
  reward_title:string;reward_details:string;instagram_url:string;
  starts_at:string;ends_at:string;benefit_expires_at:string|null;
};
export type PromotionClaim = {
  id:number;campaign_id:number;name:string;instagram_username:string;
  status:"pending"|"approved"|"rejected";created_at:string;reviewed_at:string|null;
};
export function getManagePromotions():Promise<{events:PromotionEvent[];campaigns:Promotion[]}>{
  return request("/demo/manage/promotions");
}
export function createPromotion(payload:PromotionPayload):Promise<Promotion>{
  return request("/demo/manage/promotions",{method:"POST",body:JSON.stringify(payload)});
}
export function editPromotion(id:number,payload:PromotionPayload):Promise<Promotion>{
  return request("/demo/manage/promotions/"+id,{method:"PUT",body:JSON.stringify(payload)});
}
export function setPromotionStatus(id:number,status:PromotionStatus):Promise<Promotion>{
  return request("/demo/manage/promotions/"+id+"/status",
    {method:"POST",body:JSON.stringify({status})});
}
export function getPromotionClaims(id:number):Promise<{claims:PromotionClaim[]}>{
  return request("/demo/manage/promotions/"+id+"/claims");
}
export function reviewPromotionClaim(campaignId:number,claimId:number,approve:boolean):
  Promise<{id:number;status:"approved"|"rejected"}>{
  return request("/demo/manage/promotions/"+campaignId+"/claims/"+claimId+"/review",
    {method:"POST",body:JSON.stringify({approve})});
}
export function getPublicPromotions():Promise<{campaigns:Promotion[]}>{
  return request("/demo/promotions");
}
export function getMyPromotions():Promise<{campaigns:Promotion[]}>{
  return request("/demo/me/promotions");
}
export function claimInstagramPromotion(id:number,instagram_username:string):Promise<{status:"pending"}>{
  return request("/demo/me/promotions/"+id+"/claim",
    {method:"POST",body:JSON.stringify({instagram_username})});
}

/** Private event conversations. Recipient identity is always derived server-side. */
export type EventChatMessage = {
  id:number;sender_kind:"participant"|"organizer";
  body:string;created_at:string;client_nonce:string;
};
export type EventChatThread = {
  id:number;event_id:number;event_title:string;organizer:string;
  organizer_account_id:number|null;participant_name:string|null;
  status:"open"|"closed";created_at:string;updated_at:string;unread:boolean;
};
export type EventChatDetail = {
  thread:EventChatThread|null;messages:EventChatMessage[];has_more:boolean;
  event?:{id:number;title:string};
};
export type EventChatThreads = {threads:EventChatThread[];unread?:number};
export function getMyEventChats():Promise<EventChatThreads> {
  return request("/demo/me/chats");
}
export function getEventConversation(eventId:number,invite?:string|null):Promise<EventChatDetail> {
  return request("/demo/me/events/"+eventId+"/chat",{headers:inviteHeader(invite)});
}
export function sendFirstEventMessage(eventId:number,body:string,client_nonce:string,invite?:string|null):
  Promise<{message:EventChatMessage;duplicate:boolean}> {
  return request("/demo/me/events/"+eventId+"/chat/messages",{
    method:"POST",headers:inviteHeader(invite),body:JSON.stringify({body,client_nonce})
  });
}
export function getMyConversation(id:number,before?:number):Promise<EventChatDetail> {
  return request("/demo/me/chats/"+id+(before?"?before="+before:""));
}
export function sendMyConversationMessage(id:number,body:string,client_nonce:string):
 Promise<{message:EventChatMessage;duplicate:boolean}> {
  return request("/demo/me/chats/"+id+"/messages",{method:"POST",body:JSON.stringify({body,client_nonce})});
}
export function readMyConversation(id:number):Promise<{status:string}> {
  return request("/demo/me/chats/"+id+"/read",{method:"POST"});
}
export function getManageEventChats():Promise<EventChatThreads> {
  return request("/demo/manage/chats");
}
export function getManageConversation(id:number,before?:number):Promise<EventChatDetail> {
  return request("/demo/manage/chats/"+id+(before?"?before="+before:""));
}
export function sendManageConversationMessage(id:number,body:string,client_nonce:string):
 Promise<{message:EventChatMessage;duplicate:boolean}> {
  return request("/demo/manage/chats/"+id+"/messages",{method:"POST",body:JSON.stringify({body,client_nonce})});
}
export function readManageConversation(id:number):Promise<{status:string}> {
  return request("/demo/manage/chats/"+id+"/read",{method:"POST"});
}
export function setManageConversationClosed(id:number,closed:boolean):Promise<{status:string}> {
  return request("/demo/manage/chats/"+id+"/status",{method:"POST",body:JSON.stringify({closed})});
}

export type BroadcastPreferencesData = {email_enabled:boolean;telegram_enabled:boolean;new_events_enabled:boolean};
export function getBroadcastPreferences():Promise<BroadcastPreferencesData>{
  return request("/demo/auth/broadcast-preferences");
}
export function saveBroadcastPreferences(data:BroadcastPreferencesData):Promise<BroadcastPreferencesData>{
  return request("/demo/auth/broadcast-preferences",{method:"PUT",body:JSON.stringify(data)});
}

export function updateOrganizerThresholds(ownerId:number, settings:{regular:number;insider:number;vip:number}):Promise<{tiers:OrganizerTierBenefit[]}>{
 return request(`/demo/manage/loyalty/thresholds/${ownerId}`,{method:"PUT",body:JSON.stringify(settings)});
}


/** Finance data is server-scoped to an organization owner, never team management. */
export type FinanceTotals={
  gross_sales_minor:number; refunds_minor:number; stripe_fees_minor:number;
  payouts_minor:number; net_after_processing_minor:number;
  verified_tax_minor:number|null; net_after_verified_tax_minor:number|null;
  platform_fee_minor:number; entry_count:number; tax_is_complete:boolean;
};
export type FinanceSummary={
  organization_id:number; month:string; currency:"CZK"|"EUR";
  stripe_connected:boolean; seller_verification:"verified"|"pending";
  vat_status:string; summary:FinanceTotals;
  by_event:{event_id:number;summary:FinanceTotals}[];notice:string;
};
export type FinanceEntry={
  id:number; event_id:number|null; category:string; amount_minor:number;
  currency:string; order_reference:string|null; occurred_at:string;
};
export type FinanceExpense={
  id:number;event_id:number|null;entry_type:"expense"|"reversal";
  reverses_entry_id:number|null;reversed:boolean;category:string;amount_minor:number;
  currency:"CZK"|"EUR";expense_date:string;supplier:string|null;
  reference:string|null;note:string|null;recorded_at:string;
};
export type FinanceExpenses={
  month:string;currency:"CZK"|"EUR";entries:FinanceExpense[];
  summary:{manual_expenses_minor:number;entry_count:number;by_category:Record<string,number>};
  notice:string;
};
export type FinanceStripeStatement={
  available:boolean;month?:string;currency?:string;provider_complete?:boolean;
  transaction_count?:number;provider_charge_minor?:number;provider_refund_minor?:number;
  provider_fee_minor?:number;provider_payout_outflow_minor?:number;
  provider_balance_net_minor?:number;gross_difference_minor?:number;
  payout_status_complete?:boolean;payout_stripe_paid_minor?:number;
  payout_in_flight_minor?:number;payout_failed_minor?:number;
  refund_difference_minor?:number;imported_at?:string;notice:string;
};
export type FinanceAccounting={
  month:string;currency:"CZK"|"EUR";gross_sales_minor:number;refunds_minor:number;
  verified_ledger_fees_minor:number;self_reported_expenses_minor:number;
  result_before_tax_minor:number|null;verified_tax_minor:number|null;
  tax_is_complete:boolean;sales_refunds_match_provider:boolean;
  stripe_statement:FinanceStripeStatement;notice:string;
};
export type FinanceExpenseInput={
  expense_date:string;category:"venue"|"staff"|"equipment"|"marketing"|"travel"|"services"|"other";
  amount_minor:number;currency:"CZK"|"EUR";event_id:number|null;
  supplier:string|null;reference:string|null;note:string|null;mfa_code:string;
};
export type FinanceProfile={
  legal_name:string|null; ico:string|null; dic:string|null;
  vat_status:"unverified"|"non_payer"|"payer"|"exempt";
  verified:boolean; stripe_connected:boolean; charges_enabled:boolean; payouts_enabled:boolean;
  stripe_provider_ready?:boolean|null;
};
export type FinanceContract={
  status:"pending_legal_review"|"published";accepted:boolean;
  history?:{id:number;version:string;pdf_sha256:string}[];
  contract:null|{id:number;version:string;language:string;body:string;sha256:string;approval_id:number;identity:Record<string,string>;material_terms:string;declaration:string};
};
export function getFinanceUnlockStatus():Promise<{unlocked:boolean;expires_at:string|null;unlock_minutes:number}>{
  return request("/demo/manage/finance/status");
}
export function unlockFinances(mfaCode:string):Promise<{unlocked:boolean;expires_at:string}>{
  return request("/demo/manage/finance/unlock",{method:"POST",body:JSON.stringify({mfa_code:mfaCode})});
}
function financeQuery(month:string,currency:"CZK"|"EUR",organizationId?:number):string{
  const params=new URLSearchParams({month,currency});
  if(organizationId!==undefined)params.set("organization_id",String(organizationId));
  return params.toString();
}
export function getFinanceSummary(month:string,currency:"CZK"|"EUR",organizationId?:number):
  Promise<FinanceSummary>{
  return request(`/demo/manage/finance/summary?${financeQuery(month,currency,organizationId)}`);
}
export function getFinanceAccounting(month:string,currency:"CZK"|"EUR"):
  Promise<FinanceAccounting>{
  return request(`/demo/manage/finance/accounting?${financeQuery(month,currency)}`);
}
export function refreshFinanceStripeStatement(month:string,currency:"CZK"|"EUR",mfaCode:string):
  Promise<FinanceStripeStatement>{
  return request("/demo/manage/finance/stripe-statement/refresh",{
    method:"POST",body:JSON.stringify({month,currency,mfa_code:mfaCode}),
  });
}
export function exportFinanceAccounting(month:string,currency:"CZK"|"EUR",mfaCode:string):
  Promise<{filename:string;csv:string;tax_document:false;notice:string}>{
  return request("/demo/manage/finance/accounting/export",{
    method:"POST",body:JSON.stringify({month,currency,mfa_code:mfaCode}),
  });
}
export function getFinanceEntries(month:string,currency:"CZK"|"EUR",organizationId?:number):
  Promise<{entries:FinanceEntry[]}>{
  return request(`/demo/manage/finance/entries?${financeQuery(month,currency,organizationId)}`);
}
export function getFinanceExport(month:string,currency:"CZK"|"EUR",mfaCode:string,organizationId?:number):
  Promise<{filename:string;csv:string}>{
  return request("/demo/manage/finance/export",{method:"POST",body:JSON.stringify({
    month,currency,organization_id:organizationId,mfa_code:mfaCode,
  })});
}
export function getFinanceDocuments(organizationId?:number):
  Promise<{documents:{id:number;kind:string;document_number:string;issued_at:string}[];notice:string}>{
  return request(`/demo/manage/finance/documents${organizationId!==undefined?`?organization_id=${organizationId}`:""}`);
}
export function generateFinanceAccountingPacket(month:string,currency:"CZK"|"EUR",mfaCode:string):
  Promise<{document:{id:number;kind:string;document_number:string;issued_at:string};tax_document:false;matched:boolean;notice:string}>{
  return request("/demo/manage/finance/documents/accounting-packet",{
    method:"POST",body:JSON.stringify({month,currency,mfa_code:mfaCode}),
  });
}
async function privatePdf(path:string):Promise<Blob>{
  const browser=browserWebSession();
  const telegram=typeof window!=="undefined"?
    (window as Window & {Telegram?:{WebApp?:{initData?:string}}}).Telegram?.WebApp?.initData:undefined;
  const response=await fetch(`${API_URL}${path}`,{
    method:"GET",cache:"no-store",headers:{
      "Accept":"application/pdf","X-TicketTreat-Client":"1",
      ...(browser?{Authorization:"Bearer browser-session"}:{}),
      ...(telegram?{"X-Telegram-Init-Data":telegram}:{}),
    },
  });
  if(!response.ok)throw new Error(`finance_document_download_${response.status}`);
  if(!response.headers.get("content-type")?.startsWith("application/pdf"))
    throw new Error("invalid_finance_document_response");
  return response.blob();
}
export function downloadFinanceDocument(documentId:number):Promise<Blob>{
  if(!Number.isSafeInteger(documentId)||documentId<=0)throw new Error("invalid_document_id");
  return privatePdf(`/api/v1/manage/finance/documents/${documentId}/download`);
}
export function downloadBuyerPaymentConfirmation(eventId:number):Promise<Blob>{
  if(!Number.isSafeInteger(eventId)||eventId<=0)throw new Error("invalid_event_id");
  return privatePdf(`/api/v1/me/events/${eventId}/payment-confirmation`);
}
export type BuyerPaymentDocument = {id:number;number:string};
export type BuyerPaymentRefund = {
  amount_minor:number;
  occurred_at:string;
  document:BuyerPaymentDocument|null;
};
export type BuyerPayment = {
  purchase_terms_available?:boolean;
  id:string;
  event_id:number;
  event_title:string;
  status:"paid"|"needs_review"|"partially_refunded"|"refunded";
  amount_minor:number;
  refunded_minor:number;
  currency:string;
  paid_at:string;
  payment_document:BuyerPaymentDocument|null;
  refunds:BuyerPaymentRefund[];
};
export type BuyerPaymentHistory = {
  payments:BuyerPayment[];
  has_more:boolean;
  next_offset:number|null;
  notice:string;
};
export function getBuyerPaymentHistory(offset=0,limit=20):Promise<BuyerPaymentHistory>{
  if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>50)
    throw new Error("invalid_history_pagination");
  return request(`/demo/me/payments?limit=${limit}&offset=${offset}`);
}
export function downloadBuyerPaymentDocument(attemptId:string,documentId:number):Promise<Blob>{
  if(!/^[a-f0-9]{32}$/.test(attemptId)||!Number.isSafeInteger(documentId)||documentId<=0)
    throw new Error("invalid_payment_document");
  return privatePdf(`/api/v1/me/payments/${encodeURIComponent(attemptId)}/documents/${documentId}`);
}
export function getFinanceContract(language:"cs"|"en",organizationId?:number):
  Promise<FinanceContract>{
  const params=new URLSearchParams({language});
  if(organizationId!==undefined)params.set("organization_id",String(organizationId));
  return request(`/demo/manage/finance/contract?${params}`);
}
export function acceptFinanceContract(contractId:number,digest:string,mfaCode:string,approvalId:number):
  Promise<{status:string;contract_id:number;signature_method?:string}>{
  return request("/demo/manage/finance/contract/accept",{method:"POST",body:JSON.stringify({
    contract_id:contractId,digest,confirm_authority:true,confirm_terms:true,approval_id:approvalId,mfa_code:mfaCode})});
}
export function getContractSource(id:number):Promise<{source:Record<string,unknown>;pdf_sha256:string}>{
  if(!Number.isSafeInteger(id)||id<=0)throw new Error("invalid_document_id");
  return request(`/demo/manage/finance/contract/archive/${id}/source`);
}
export function downloadContractEvidence(id:number):Promise<Blob>{
  if(!Number.isSafeInteger(id)||id<=0)throw new Error("invalid_document_id");
  return privatePdf(`/demo/manage/finance/contract/archive/${id}`);
}
export function getFinanceProfile():Promise<FinanceProfile>{
  return request("/demo/manage/finance/profile");
}
export function updateFinanceProfile(payload:{
  legal_name:string;ico:string;dic:string|null;vat_status:"non_payer"|"payer"|"exempt";mfa_code:string;
}):Promise<FinanceProfile>{
  return request("/demo/manage/finance/profile",{method:"PUT",body:JSON.stringify(payload)});
}
export function getFinanceExpenseEvents():Promise<{events:{id:number;title:string;starts_at:string|null}[]}>{
  return request("/demo/manage/finance/events");
}
export function getFinanceExpenses(month:string,currency:"CZK"|"EUR"):Promise<FinanceExpenses>{
  return request(`/demo/manage/finance/expenses?${financeQuery(month,currency)}`);
}
export function createFinanceExpense(payload:FinanceExpenseInput):Promise<{entry:FinanceExpense;status:string}>{
  return request("/demo/manage/finance/expenses",{method:"POST",body:JSON.stringify(payload)});
}
export function reverseFinanceExpense(id:number,reason:string,mfaCode:string):
  Promise<{entry:FinanceExpense;status:string}>{
  return request(`/demo/manage/finance/expenses/${id}/reverse`,{
    method:"POST",body:JSON.stringify({reason,mfa_code:mfaCode})});
}
export function exportFinanceExpenses(month:string,currency:"CZK"|"EUR",mfaCode:string):
  Promise<{filename:string;csv:string;verified:false}>{
  return request("/demo/manage/finance/expenses/export",{
    method:"POST",body:JSON.stringify({month,currency,mfa_code:mfaCode})});
}

export function getBuyerPurchaseTerms(attemptId:string):Promise<{text:string}>{return request(`/demo/me/payments/${encodeURIComponent(attemptId)}/purchase-terms`);}
