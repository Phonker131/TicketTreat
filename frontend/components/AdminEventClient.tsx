"use client";
import Link from "next/link";
import {OrganizerRules} from "@/components/OrganizerRules";
import {useRouter} from "next/navigation";
import QRCode from "qrcode";
import { useParams } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {eventAdminText} from "@/lib/event-admin-i18n";
import {userFacingError} from "@/lib/user-facing-errors";
import {localeForLanguage} from "@/lib/i18n";
import {formatDate} from "@/lib/format";
import { ReminderEditor } from "@/components/ReminderEditor";
import {
  getManageMe,getManageEvent,getManageParticipants,getEventEmailStatus,
  editManageEvent,cancelManageEvent,deleteManageEvent,exportManageParticipantsCsv,uploadManageGalleryPhoto,deleteManageGalleryPhoto,deleteManageGalleryLink,deleteManagePoster,orderManageGallery,
  setManagePublication,setManageVisibility,duplicateManageEvent,
  checkInManagedTicket,listManageOrganizers,assignManageOwner,getManageAudit,
  getPilotInsights,getPilotSettings,updatePilotSettings,getPilotStaff,grantPilotStaff,notifyPilotStaff,revokePilotStaff,sendEventAnnouncement,checkInByList,
  removeManageParticipant,removeManageWaitlistGuest,
  getManagePaidReservations,decidePaidReservation,
} from "@/lib/api";
import { getWebToken } from "@/lib/session";
import {PhotoViewer, PosterViewer} from "./PhotoViewer";
import {prepareGalleryPhoto} from "@/lib/gallery-photo";
import type { AdminEventTickets,ManageEvent,ManageIdentity,OrganizerIdentity,LanguageCode } from "@/lib/types";
import {TagIcon,isEventTag,type EventTag} from "@/lib/event-tags";
import {useEventCategories,categoryLabel} from "@/lib/event-categories";
import type {EventEmailStatus,PilotInsights,PilotSettings,CheckinStaff} from "@/lib/api";

type Tab="overview"|"details"|"media"|"guests"|"notify"|"analytics"|"moderation";
const TABS:Tab[]=["overview","details","media","guests","notify","analytics","moderation"];
const TAB_WORDS:Record<LanguageCode,Record<Tab,string>>={
  ru:{overview:"Обзор",details:"Описание",media:"Фото",guests:"Гости",notify:"Напоминания",analytics:"Аналитика",moderation:"Модерация"},
  en:{overview:"Overview",details:"Details",media:"Photos",guests:"Guests",notify:"Reminders",analytics:"Analytics",moderation:"Moderation"},
  cs:{overview:"Přehled",details:"Údaje",media:"Fotky",guests:"Hosté",notify:"Připomínky",analytics:"Analytika",moderation:"Moderace"},
  uk:{overview:"Огляд",details:"Опис",media:"Фото",guests:"Гості",notify:"Нагадування",analytics:"Аналітика",moderation:"Модерація"},
};
function asLocal(value: string|null): string {
  if(!value)return "";
  return value.slice(0,16);
}
class LocalValidationError extends Error {}
const STAFF_COPY:Record<LanguageCode,{queued:string;unavailable:string;already:string;resend:string;instructions:string}>={
  en:{queued:"Scanner instructions queued through: ",unavailable:"Access is active, but notification delivery is not available. Share the scanner link directly.",already:"This account already has access. Use Send instructions to notify them again.",resend:"Send instructions",instructions:"Staff sign in with their own TicketTreat account, then open Profile → Check-in access → Scanner. No organizer privileges are needed."},
  cs:{queued:"Pokyny ke skeneru jsou ve frontě přes: ",unavailable:"Přístup je aktivní, ale doručování oznámení není dostupné. Předejte odkaz na skener přímo.",already:"Tento účet již má přístup. Použijte Znovu poslat pokyny.",resend:"Znovu poslat pokyny",instructions:"Personál se přihlásí vlastním účtem TicketTreat a otevře Profil → Přístup ke skeneru → Skener. Nepotřebuje práva pořadatele."},
  ru:{queued:"Инструкция к сканеру поставлена в очередь: ",unavailable:"Доступ активен, но доставка уведомлений сейчас недоступна. Передай ссылку на сканер напрямую.",already:"У аккаунта уже есть доступ. Нажми «Отправить инструкцию», чтобы уведомить повторно.",resend:"Отправить инструкцию",instructions:"Сотрудник входит в свой TicketTreat-аккаунт и открывает Профиль → Доступ к сканеру → Сканер. Права организатора не требуются."},
  uk:{queued:"Інструкцію до сканера поставлено в чергу через: ",unavailable:"Доступ активний, але доставка повідомлень зараз недоступна. Передайте посилання на сканер напряму.",already:"Акаунт уже має доступ. Натисніть «Надіслати інструкцію», щоб повторити.",resend:"Надіслати інструкцію",instructions:"Працівник входить у свій TicketTreat-акаунт і відкриває Профіль → Доступ до сканера → Сканер. Права організатора не потрібні."},
};
function formattedError(e:unknown,language:LanguageCode):string {
  return e instanceof LocalValidationError ? e.message : userFacingError(e,language);
}
function posterData(file:File):Promise<string> {return prepareGalleryPhoto(file);}
export function AdminEventClient(){
  const {language}=useLanguage();
  const tr=(phrase:string)=>eventAdminText(language,phrase);
  const staffCopy=STAFF_COPY[language];
  const router=useRouter();
  const params=useParams<{id:string}>(),eventId=Number(params?.id);
  const [identity,setIdentity]=useState<ManageIdentity|null>(null);
  const categories=useEventCategories();
  const [event,setEvent]=useState<ManageEvent|null>(null);
  const [data,setData]=useState<AdminEventTickets|null>(null);
  type RemoveTarget={kind:"ticket"|"waitlist";id:number;name:string;paid:boolean};
  const [removeTarget,setRemoveTarget]=useState<RemoveTarget|null>(null);
  const [removeReason,setRemoveReason]=useState("");
  const [removeError,setRemoveError]=useState("");
  const removeDialogRef=useRef<HTMLDialogElement>(null);
  const [manualCode,setManualCode]=useState("");
  const [codeError,setCodeError]=useState("");
  function normalizePrintedTicketCode(raw:string):string {
    const normalized=raw.normalize("NFKC").toUpperCase().replace(/[\s-]+/g,"");
    // TT is a fixed prefix; the ten-character suffix is a non-sequential
    // hexadecimal digest of the private QR credential, not the ticket ID.
    if(!normalized.startsWith("TT"))return normalized;
    return "TT"+normalized.slice(2).replace(/O/g,"0").replace(/I/g,"1");
  }

  const [emailStatus,setEmailStatus]=useState<EventEmailStatus|null>(null);
  const [pilotInsights,setPilotInsights]=useState<PilotInsights|null>(null);
  const [pilotSettings,setPilotSettings]=useState<PilotSettings>({signup_cutoff_minutes:0,reminder_minutes:[10080,1440,180],waitlist_offer_minutes:0,event_duration_minutes:180});
  const [pilotStaff,setPilotStaff]=useState<CheckinStaff[]>([]);
  const [staffEmail,setStaffEmail]=useState("");
  const [reminderMessage,setReminderMessage]=useState("Your TicketTreat event starts soon.");
  const [announcementCategory,setAnnouncementCategory]=useState<"access"|"logistics"|"schedule">("logistics");
  const [announcementText,setAnnouncementText]=useState("");
  const [organizers,setOrganizers]=useState<OrganizerIdentity[]>([]);
  const [audit,setAudit]=useState<{action:string;details:string;actor_account_id:number;at:string}[]>([]);
  const [error,setError]=useState(""),[notice,setNotice]=useState("");
  const [upload,setUpload]=useState<{done:number;total:number}|null>(null);
  const [dropActive,setDropActive]=useState(false);
  useEffect(()=>{
    if(new URLSearchParams(window.location.search).has("photo_upload_failed"))
      setError(language==="cs"?"Koncept je uložen, ale některé fotografie se nepodařilo nahrát. Zkontrolujte galerii níže a nahrajte chybějící soubory znovu.":"Your draft is saved, but some photos could not be uploaded. Check the gallery below and upload the missing files again.");
  },[language]);
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false);
  const [showCancel,setShowCancel]=useState(false);
  const [tab,setTab]=useState<Tab>("overview");
  useEffect(()=>{const hash=window.location.hash.slice(1);if((TABS as string[]).includes(hash))setTab(hash as Tab)},[]);
  // On phones the tab strip scrolls sideways; keep the active tab in view.
  useEffect(()=>{document.querySelector('.tp-tabs [aria-selected="true"]')?.scrollIntoView({block:"nearest",inline:"center"})},[tab]);
  const pickTab=(next:Tab)=>{setTab(next);window.history.replaceState(null,"","#"+next)};
  const cancelDialogRef=useRef<HTMLDialogElement>(null);
  const [cancelError,setCancelError]=useState("");
  const [reason,setReason]=useState(""),[owner,setOwner]=useState("");
  const [scheduleDate,setScheduleDate]=useState("");
  const [scheduleTime,setScheduleTime]=useState("");
  const scheduleAt=scheduleDate&&scheduleTime?`${scheduleDate}T${scheduleTime}`:"";
  const [poster,setPoster]=useState<File|null>(null);
  const [posterPreview,setPosterPreview]=useState("");
  const [posterStatus,setPosterStatus]=useState("");
  const [posterError,setPosterError]=useState("");
  const posterInputRef=useRef<HTMLInputElement>(null);
  useEffect(()=>{
    if(!poster){setPosterPreview("");return;}
    const url=URL.createObjectURL(poster);setPosterPreview(url);
    return()=>URL.revokeObjectURL(url);
  },[poster]);
  const [title,setTitle]=useState(""),[location,setLocation]=useState(""),[city,setCity]=useState("");
  const [organizer,setOrganizer]=useState(""),[description,setDescription]=useState("");
  const [video,setVideo]=useState("");
  const [startsAt,setStartsAt]=useState(""),[capacity,setCapacity]=useState("30");
  const [price,setPrice]=useState("0"),[currency,setCurrency]=useState("CZK");
  const [languages,setLanguages]=useState<LanguageCode[]>(["en","ru"]);
  const [venueUrl,setVenueUrl]=useState("");
  const [organizerUrl,setOrganizerUrl]=useState("");
  const [tags,setTags]=useState<EventTag[]>([]);
  async function reload(){
    const token=getWebToken();if(!token)throw new LocalValidationError(tr("Сначала войди в профиль."));
    const [me,ev,tickets]=await Promise.all([
      getManageMe(token),getManageEvent(eventId,token),getManageParticipants(token,eventId)
    ]);
    setIdentity(me);setEvent(ev);setData(tickets);
    setReminderMessage(ev.reminder_text||tr("Your TicketTreat event starts soon."));
    void getEventEmailStatus(token,eventId).then(setEmailStatus).catch(()=>setEmailStatus(null));
    void getPilotInsights(token,eventId).then(setPilotInsights).catch(()=>setPilotInsights(null));
    void getPilotSettings(token,eventId).then(setPilotSettings).catch(()=>{});
    void getPilotStaff(token,eventId).then(setPilotStaff).catch(()=>setPilotStaff([]));
    setTitle(ev.title);setLocation(ev.location||"");setCity(ev.city||"Praha");setOrganizer(ev.organizer||"TicketTreat");
    setDescription(ev.description||"");setVideo(ev.video_url||"");setStartsAt(asLocal(ev.starts_at));
    setCapacity(String(ev.max_participants??30));setPrice(String(ev.price??0));
    setCurrency(ev.currency||"CZK");setLanguages(ev.languages||[]);
    setVenueUrl(ev.venue_url||"");setOrganizerUrl(ev.organizer_url||"");setTags((ev.tags||[]).filter(isEventTag));
    setOwner(ev.owner_account_id==null?"":String(ev.owner_account_id));
    if(me.role==="global_admin"){
      const [list,history]=await Promise.all([
        listManageOrganizers(token),getManageAudit(token,eventId)
      ]);
      setOrganizers(list);setAudit(history);
    }
  }
  useEffect(()=>{if(!eventId)return;let active=true;
    reload().catch(e=>{if(active)setError(formattedError(e,language));}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false};
  },[eventId]);
  useEffect(()=>{
    if(!Number.isInteger(eventId)||eventId<=0)return;
    // Read-only live counters for teams scanning on several devices.
    const timer=window.setInterval(()=>{
      if(document.visibilityState!=="visible")return;
      const token=getWebToken();if(!token)return;
      void getPilotInsights(token,eventId).then(setPilotInsights).catch(()=>{});
    },15000);
    return()=>window.clearInterval(timer);
  },[eventId]);

  async function saveChanges(e:FormEvent){
    e.preventDefault();const token=getWebToken();if(!token||!event)return;
    if(busy)return;
    setBusy(true);setError("");setNotice("");setPosterError("");
    setPosterStatus(language==="cs"?"Ukládání změn a nahrávání plakátu…":"Saving changes and uploading the poster…");
    try{
      let image:string|undefined;
      if(poster && poster.size>0) {
        if(poster.size>25*1024*1024)throw new LocalValidationError(language==="cs"?"Obrázek musí mít maximálně 25 MB.":"Choose an image smaller than 25 MB.");
        if(poster.type&&!poster.type.startsWith("image/"))throw new LocalValidationError(language==="cs"?"Vyberte obrázek.":"Choose an image file.");
        try{image=await posterData(poster);}
        catch{throw new LocalValidationError(language==="cs"?"Obrázek se nepodařilo zpracovat. Zkuste JPG, PNG nebo WebP.":"Could not process this image. Try JPG, PNG or WebP.");}
      }
      if(!languages.length)throw new LocalValidationError(tr("Выбери язык."));
      const payload:Record<string,unknown>={
        title:title.trim(),organizer:organizer.trim(),description,location,
        // Omit gallery_urls: existing legacy images must survive a normal
        // details save. New images are uploaded through the file picker.
        video_url:video.trim(),
        country_code:"CZ",city:city.trim(),
        max_participants:Number(capacity),
        price:String(price),currency,
        starts_at:startsAt+":00",languages,
        venue_url:venueUrl.trim(),organizer_url:organizerUrl.trim(),tags,
      };
      if(image)payload.poster_data_url=image;
      await editManageEvent(token,eventId,payload);
      setPosterStatus(poster?(language==="cs"?"Nový plakát byl uložen.":"New poster saved successfully."):tr("Изменения сохранены."));
      setNotice(tr("Изменения сохранены."));
      try{
        await reload();setPoster(null);
        if(posterInputRef.current)posterInputRef.current.value="";
      }catch{
        setPosterError(language==="cs"?"Změny jsou uložené, ale náhled se nepodařilo obnovit. Obnovte stránku.":"Changes are saved, but the preview could not refresh. Reload the page.");
      }
    }catch(e){setPosterStatus("");setPosterError(formattedError(e,language));setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  useEffect(()=>{
    const dialog=cancelDialogRef.current;
    if(!dialog)return;
    if(showCancel && !event?.is_cancelled){
      if(!dialog.open)dialog.showModal();
    }else if(dialog.open){
      dialog.close();
    }
  },[showCancel,event?.is_cancelled]);

  function openCancelDialog(){
    setReason("");
    setCancelError("");
    setShowCancel(true);
  }
  async function cancel(e:FormEvent) {
    e.preventDefault();
    if(busy)return;
    const token=getWebToken();
    if(!token){setCancelError(tr("Сессия завершилась. Войди в профиль и повтори попытку."));return;}
    if(reason.trim().length<8){
      setCancelError(tr("Причина отмены должна содержать не менее 8 символов."));
      return;
    }
    if(!window.confirm(tr("Окончательно отменить мероприятие? Регистрация закроется, активные билеты будут аннулированы. Уведомления подтверждённым участникам будут поставлены в очередь.")))return;
    setBusy(true);setCancelError("");setError("");setNotice("");
    try{
      await cancelManageEvent(token,eventId,reason.trim());
      setShowCancel(false);
      setNotice(tr("Мероприятие отменено. Регистрация закрыта, причина сохранена."));
      try{await reload();}catch(e){setError(tr("Мероприятие отменено, но не удалось обновить страницу: ")+formattedError(e,language));}
    }catch(e){
      setCancelError(formattedError(e,language));
    }finally{setBusy(false);}
  }
  async function removeUnusedEvent(){
    if(busy||!event)return;
    const title=event.title,id=event.id;
    const question=language==="ru"
      ?`Безвозвратно удалить мероприятие «${title}» (#${id}) из базы и всех списков? Удаление возможно только без регистраций, билетов, платежей и истории уведомлений.`
      :language==="cs"
      ?`Trvale smazat akci „${title}“ (#${id}) z databáze a všech seznamů? Lze smazat pouze akci bez registrací, vstupenek, plateb a historie oznámení.`
      :language==="uk"
      ?`Назавжди видалити подію «${title}» (#${id}) з бази та всіх списків? Видалення можливе лише без реєстрацій, квитків, платежів і сповіщень.`
      :`Permanently remove “${title}” (#${id}) from the database and all event lists? Only events without registration, ticket, payment or notification history can be deleted.`;
    if(!window.confirm(question))return;
    const prompt=language==="ru"?`Для подтверждения введи ID мероприятия: ${id}`:
      language==="cs"?`Pro potvrzení zadejte ID akce: ${id}`:
      language==="uk"?`Для підтвердження введи ID події: ${id}`:
      `Type the event ID to confirm permanent deletion: ${id}`;
    if(window.prompt(prompt)!==String(id))return;
    const token=getWebToken();
    if(!token){setError(tr("Сессия завершилась. Войди в профиль и повтори попытку."));return;}
    setBusy(true);setError("");setNotice("");
    try{
      await deleteManageEvent(token,id);
      router.replace("/admin");
    }catch(e){
      setError(formattedError(e,language));
      setBusy(false);
    }
  }
  async function assign(){
    const token=getWebToken();if(!token||!owner)return;
    setBusy(true);setError("");setNotice("");
    try{
      await assignManageOwner(token,eventId,Number(owner));
      await reload();setNotice(tr("Владелец ивента обновлён."));
    }catch(e){setError(formattedError(e,language));}finally{setBusy(false);}
  }
  // Any phone or camera photo works: it is shrunk in the browser, uploaded one by one,
  // and one bad file never stops the rest.
  async function uploadPhotos(list: FileList|null) {
    const token=getWebToken();
    const chosen=Array.from(list||[]);
    const oversized=chosen.filter(f=>f.size>25*1024*1024).length;
    const invalid=chosen.filter(f=>f.type&&!f.type.startsWith("image/")).length;
    const files=chosen.filter(f=>f.size<=25*1024*1024&&(!f.type||f.type.startsWith("image/")));
    if(!token)return;
    if(!files.length){
      if(chosen.length)setError(language==="cs"?"Vyberte fotografie do 25 MB.":"Choose image files smaller than 25 MB.");
      return;
    }
    const free=Math.max(0,8-(event?.gallery_urls?.length||0));
    if(!free){setNotice("");setError(tr("Не более 8 фотографий на мероприятие."));return;}
    const batch=files.slice(0,free);
    setBusy(true);setError("");setNotice("");setUpload({done:0,total:batch.length});
    let failed=0;
    const failures:string[]=[];
    for(const [i,file] of batch.entries()){
      try{await uploadManageGalleryPhoto(token,eventId,await prepareGalleryPhoto(file));}
      catch(e){failed++;failures.push(formattedError(e,language));}
      setUpload({done:i+1,total:batch.length});
    }
    try{
      // Refresh only server media: a full reload resets unsaved event title,
      // description, venue and time while the user is editing.
      const refreshed=await getManageEvent(eventId,token);
      setEvent(refreshed);
    }catch{/* the list refreshes on the next visit */}
    setUpload(null);setBusy(false);
    const added=batch.length-failed,skipped=files.length-batch.length;
    if(added)setNotice(tr("Загружено фото: {n}.").replace("{n}",String(added)));
    const problems=[
      failed?(language==="cs"?`Nepodařilo se nahrát ${failed} fotek: ${failures[0]||"Zkuste to znovu."}`:`Could not upload ${failed} photo(s): ${failures[0]||"Please try again."}`):"",
      skipped?tr("В галерее максимум 8 фото, лишние не загружены: {n}.").replace("{n}",String(skipped)):"",
      oversized?(language==="cs"?`${oversized} fotografií přesahuje 25 MB.`:`${oversized} photo(s) exceed 25 MB.`):"",
      invalid?(language==="cs"?`${invalid} souborů není obrázek.`:`${invalid} file(s) are not images.`):"",
    ].filter(Boolean).join(" ");
    if(problems)setError(problems);
  }
  async function removePhoto(photo:{id:number}|{url:string}|"poster"){
    const token=getWebToken();if(!token)return;
    const confirmation=photo==="poster"?(language==="cs"?"Odebrat plakát této akce?":"Remove this event’s poster?"):tr("Удалить фотографию из галереи?");
    if(!window.confirm(confirmation))return;
    setBusy(true);setError("");setNotice("");
    try{
      if(photo==="poster")await deleteManagePoster(token,eventId);
      else if("id" in photo)await deleteManageGalleryPhoto(token,eventId,photo.id);
      else await deleteManageGalleryLink(token,eventId,photo.url);
      setEvent(await getManageEvent(eventId,token));
      if(photo==="poster"){setPosterStatus("");setPosterError("");}
      setNotice(photo==="poster"?(language==="cs"?"Plakát byl odebrán.":"Poster removed."):tr("Фотография удалена."));
    }catch(e){setError(formattedError(e,language))}
    finally{setBusy(false)}
  }
  function admitByPrintedCode(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const code=normalizePrintedTicketCode(manualCode);
    if(!/^TT[A-F0-9]{10}$/.test(code)){
      setCodeError(language==="cs"?"Zadejte platný kód vstupenky, například TT-7A3D5C9E2B.":language==="uk"?"Введіть код квитка, наприклад TT-7A3D5C9E2B.":language==="en"?"Enter a ticket code such as TT-7A3D5C9E2B.":"Введи код билета, например TT-7A3D5C9E2B.");
      return;
    }
    const ticket=data?.tickets.find(item=>normalizePrintedTicketCode(item.code)===code);
    if(!ticket){
      setCodeError(language==="cs"?"Vstupenka nebyla pro tuto akci nalezena. Zkontrolujte kód.":language==="uk"?"Квиток не знайдено на цій події. Перевір код.":language==="en"?"No matching ticket for this event. Check the code.":"Билет этого ивента не найден. Проверь код.");
      return;
    }
    if(ticket.checked_in_at){
      setCodeError(language==="cs"?"Tato vstupenka již byla odbavena.":language==="uk"?"За цим квитком уже пройшли.":language==="en"?"This ticket has already been checked in.":"По этому билету уже прошли.");
      return;
    }
    if(ticket.ticket_status!=="active"){
      setCodeError(language==="cs"?"Vstupenka není aktivní.":language==="uk"?"Квиток неактивний.":language==="en"?"This ticket is not active.":"Билет неактивен.");
      return;
    }
    setCodeError("");
    void manualCheckIn(ticket.id,[ticket.guest?.first_name,ticket.guest?.last_name].filter(Boolean).join(" ")||`#${ticket.id}`);
  }
  async function manualCheckIn(ticketId:number,guestName:string){
    const token=getWebToken();if(!token)return;
    const confirmation=language==="cs"?`Odbavit hosta ${guestName} bez skenování QR? Akce bude zaznamenána v historii.`
      :language==="en"?`Check in ${guestName} without scanning their QR ticket? This action will be audited.`
      :language==="uk"?`Відзначити вхід учасника ${guestName} без сканування QR? Дія збережеться в журналі.`
      :`Отметить вход участника ${guestName} без сканирования QR? Действие сохранится в журнале.`;
    if(!window.confirm(confirmation))return;
    setBusy(true);setError("");setNotice("");
    try{const result=await checkInByList(token,eventId,ticketId);await reload();
      setNotice(result.status==="already_checked_in"?tr("Этот билет уже отмечен."):tr("Участник отмечен на входе."));}
    catch(e){setError(formattedError(e,language));}finally{setBusy(false);}
  }
  function askRemoveParticipant(kind:"ticket"|"waitlist",id:number,name:string,paid=false){
    setRemoveTarget({kind,id,name,paid});
    setRemoveReason("");setRemoveError("");
    window.requestAnimationFrame(()=>{if(!removeDialogRef.current?.open)removeDialogRef.current?.showModal();});
  }
  async function confirmRemoveParticipant(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(!removeTarget||removeReason.trim().length<8)return;
    const token=getWebToken();
    if(!token){setRemoveError(tr("Сессия завершилась. Войди в профиль и повтори попытку."));return;}
    setBusy(true);setRemoveError("");setError("");setNotice("");
    try{
      const result=removeTarget.kind==="ticket"
        ?await removeManageParticipant(token,eventId,removeTarget.id,removeReason.trim())
        :await removeManageWaitlistGuest(token,eventId,removeTarget.id,removeReason.trim());
      removeDialogRef.current?.close();
      setRemoveTarget(null);setRemoveReason("");
      await reload();
      setNotice(language==="cs"
        ?result.promoted_ticket_id?"Registrace zrušena a místo bylo uvolněno dalšímu hostovi.":"Host byl odebrán z akce."
        :language==="en"
        ?result.promoted_ticket_id?"Registration cancelled; a waiting guest received the free spot.":"Participant removed from the event."
        :language==="uk"
        ?result.promoted_ticket_id?"Реєстрацію скасовано, вільне місце передано наступному гостю.":"Учасника видалено з події."
        :result.promoted_ticket_id?"Регистрация отменена, свободное место передано следующему гостю.":"Участник отписан от мероприятия.");
      if(result.manual_payment_followup_required)setNotice(
        language==="cs"?"Vstupenka zrušena. Zkontrolujte platbu a případné vrácení peněz přímo s hostem; TicketTreat peníze nevrací automaticky."
        :language==="en"?"Ticket cancelled. Review the payment and any refund directly with the guest; TicketTreat does not automatically refund money."
        :language==="uk"?"Квиток скасовано. Перевірте оплату й можливе повернення коштів напряму з гостем; TicketTreat не повертає гроші автоматично."
        :"Билет отменён. Проверь оплату и возможный возврат напрямую с гостем; TicketTreat не возвращает деньги автоматически.");
    }catch(cause){setRemoveError(formattedError(cause,language));}
    finally{setBusy(false);}
  }

  async function sendOperationalNotice(){
    const token=getWebToken();if(!token||!event||announcementText.trim().length<20)return;
    if(!window.confirm(tr("Отправить важное сообщение всем подтверждённым владельцам действующих билетов?")))return;
    setBusy(true);setError("");setNotice("");
    try{const result=await sendEventAnnouncement(token,eventId,{
      category:announcementCategory,message:announcementText.trim()});
      setAnnouncementText("");await reload();
      setNotice(`${tr("В очереди: ")}${result.eligible_notification_deliveries} ${tr("доставок через email и/или Telegram.")}`);
    }catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function savePilotPolicy(){
    const token=getWebToken();if(!token)return;
    setBusy(true);setError("");setNotice("");
    try{
      if(!pilotSettings.reminder_minutes.length||!reminderMessage.trim())throw new LocalValidationError(tr("Укажи расписание и текст напоминания."));
      await updatePilotSettings(token,eventId,{...pilotSettings,reminder_text:reminderMessage.trim()});
      await reload();setNotice(tr("Расписание напоминаний и текст организатора сохранены."));
    }catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function addCheckinStaff(){
    const token=getWebToken();if(!token||!staffEmail.trim())return;
    setBusy(true);setError("");
    try{const result=await grantPilotStaff(token,eventId,staffEmail.trim());setStaffEmail("");await reload();
      setNotice(result.status==="already_granted"?staffCopy.already:
        result.queued_channels?.length?staffCopy.queued+result.queued_channels.map(channel=>channel.toLowerCase()==="telegram"?(language==="cs"?"dřívější kanál":"previous channel"):channel).join(", "):staffCopy.unavailable);}
    catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function sendCheckinInstructions(id:number){
    const token=getWebToken();if(!token)return;
    setBusy(true);setError("");setNotice("");
    try{
      const result=await notifyPilotStaff(token,eventId,id);
      setNotice(result.queued_channels.length?staffCopy.queued+result.queued_channels.map(channel=>channel.toLowerCase()==="telegram"?(language==="cs"?"dřívější kanál":"previous channel"):channel).join(", "):staffCopy.unavailable);
    }catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function removeCheckinStaff(id:number){
    const token=getWebToken();if(!token||!window.confirm(tr("Отозвать доступ к сканированию?")))return;
    setBusy(true);setError("");
    try{await revokePilotStaff(token,eventId,id);await reload();setNotice(tr("Доступ отозван."));}
    catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function updateMediaOrder(photoId:number,direction:-1|1|0){
    const token=getWebToken(),photos=[...(event?.uploaded_gallery||[])];
    if(!token||!photos.length)return;
    const index=photos.findIndex(p=>p.id===photoId);
    if(index<0)return;
    let cover=photos.find(p=>p.is_cover)?.id ?? photos[0].id;
    if(direction===0)cover=photoId;
    else{
      const other=index+direction;
      if(other<0||other>=photos.length)return;
      [photos[index],photos[other]]=[photos[other],photos[index]];
    }
    setBusy(true);setError("");
    try{await orderManageGallery(token,eventId,photos.map(p=>p.id),cover);
      await reload();setNotice(tr("Галерея обновлена."));}
    catch(e){setError(formattedError(e,language));}
    finally{setBusy(false);}
  }
  async function changeVisibility(visibility:"public"|"link_only"){
    if(!event||event.visibility===visibility)return;
    if(!window.confirm(visibility==="public"?
      (language==="ru"?"Сделать мероприятие доступным всем и показать в каталоге?":language==="cs"?"Zveřejnit událost v katalogu?":language==="uk"?"Показати подію всім у каталозі?":"Make this event public and list it in the catalog?"):
      (language==="ru"?"Скрыть мероприятие из каталога и открыть только по новой секретной ссылке?":language==="cs"?"Skrýt akci v katalogu a přístup povolit pouze přes nový odkaz?":language==="uk"?"Приховати подію з каталогу та відкрити лише за новим посиланням?":"Hide from the catalog and require a new invitation link?")))return;
    const token=getWebToken();if(!token)return;
    setBusy(true);setError("");setNotice("");
    try{await setManageVisibility(token,eventId,visibility);await reload();
      setNotice(visibility==="link_only"?
        (language==="ru"?"Закрытый доступ включён. Скопируй ссылку-приглашение ниже.":"Invitation-only access enabled. Copy the private link below."):
        (language==="ru"?"Мероприятие стало публичным.":"Event is now public."));
    }catch(e){setError(formattedError(e,language))}finally{setBusy(false)}
  }
  async function publication(status:"draft"|"scheduled"|"published"){
    const token=getWebToken();if(!token||!event)return;
    if(status==="published"&&!window.confirm(event.visibility==="link_only"?
      (language==="ru"?"Открыть регистрацию только по ссылке-приглашению?":"Allow registration only via the invitation link?"):
      tr("Открыть мероприятие для всех и разрешить бесплатную регистрацию?")))return;
    if(status==="draft"&&!window.confirm(tr("Снять мероприятие с публикации? Это возможно только без участников.")))return;
    setBusy(true);setError("");setNotice("");
    try{
      const when=status==="scheduled" ? new Date(scheduleAt).toISOString() : undefined;
      await setManagePublication(token,eventId,{status,publish_at:when});
      await reload();
      setNotice(status==="published"?tr("Мероприятие опубликовано."):status==="scheduled"?tr("Публикация запланирована."):tr("Мероприятие сохранено как черновик."));
    }catch(e){setError(formattedError(e,language))}finally{setBusy(false)}
  }
  async function duplicate(){
    const token=getWebToken();if(!token||!event)return;
    if(!window.confirm(tr("Создать закрытую копию этого ивента без участников и билетов?")))return;
    setBusy(true);setError("");setNotice("");
    try{
      const next=await duplicateManageEvent(token,eventId);
      router.push(`/admin/events/${next.id}`);
    }catch(e){setError(formattedError(e,language));setBusy(false)}
  }
  async function downloadPromotionQR(){
    if(!event||!event.publication?.visible)return;
    const url=event.visibility==="link_only"?event.invite_url:window.location.origin+`/events/${eventId}`;
    if(!url)return;
    const png=await QRCode.toDataURL(url,{width:960,margin:3,
      color:{dark:"#1E0A28",light:"#FFFFFF"}});
    const link=document.createElement("a");
    link.href=png;link.download=`tickettreat-event-${eventId}-qr.png`;
    link.click();
  }
  async function copyEventLink(){
    if(!event?.publication?.visible)return;
    const url=event.visibility==="link_only"?event.invite_url:window.location.origin+`/events/${eventId}`;
    if(!url)return;
    try{await navigator.clipboard.writeText(url);setNotice(event.visibility==="link_only"?
      (language==="ru"?"Секретная ссылка-приглашение скопирована.":"Private invite link copied."):tr("Публичная ссылка скопирована."));}
    catch{setError(tr("Не удалось скопировать ссылку. Открой публичную страницу."))}
  }
  async function csv(){
    const token=getWebToken();if(!token)return;
    setBusy(true);try{await exportManageParticipantsCsv(token,eventId);}
    catch(e){setError(formattedError(e,language));}finally{setBusy(false);}
  }
  async function checkIn(qr:string){
    const token=getWebToken();if(!token)return;
    setBusy(true);setError("");
    try{
      const result=await checkInManagedTicket(token,qr,eventId);
      await reload();
      setNotice(result.status==="already_checked_in"
        ?tr("Этот билет уже отмечен.")
        :tr("Check-in выполнен."));
    }
    catch(e){setError(formattedError(e,language));}finally{setBusy(false);}
  }
  function removePhotoButton(photo:{id:number}|{url:string}){
    return <button type="button" className="button button-outline" disabled={busy}
      onClick={()=>void removePhoto(photo)}>{language==="cs"?"Odebrat fotografii":"Remove photo"}</button>;
  }
  const removePosterButton=<button type="button" className="button button-outline" disabled={busy}
    onClick={()=>void removePhoto("poster")}>{language==="cs"?"Odebrat plakát":"Remove poster"}</button>;
  const uploaded=event?.uploaded_gallery||[];
  const linked=event?.external_gallery_urls||[];
  const photos=[...uploaded.map(photo=>photo.url),...linked];
  const gallery=photos.length>0&&<PhotoViewer sources={photos}>{thumbnail=><div className="event-media-gallery tt-gal-grid">
          {uploaded.map((photo,i)=><div key={photo.id} className={photo.is_cover?"is-cover":undefined}>
            {thumbnail(i,<img src={photo.url} alt="" referrerPolicy="no-referrer"/>)}
            {photo.is_cover&&<span className="tt-gal-cover">{tr("Обложка")}</span>}
            <div className="admin-event-actions">
              {tab==="media"&&<>
              <button type="button" className="button button-outline" disabled={busy||i===0}
                onClick={()=>updateMediaOrder(photo.id,-1)} aria-label={tr("Переместить фото назад")}><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 15 6-6 6 6"/></svg></button>
              <button type="button" className="button button-outline" disabled={busy||i===(event?.uploaded_gallery?.length||0)-1}
                onClick={()=>updateMediaOrder(photo.id,1)} aria-label={tr("Переместить фото вперёд")}><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
              <button type="button" className="button button-outline" disabled={busy||photo.is_cover}
                onClick={()=>updateMediaOrder(photo.id,0)}>
                {photo.is_cover?tr("✓ Обложка"):tr("Сделать обложкой")}</button>
              </>}
              {removePhotoButton({id:photo.id})}
            </div>
          </div>)}
          {linked.map((url,i)=><div key={`${i}-${url}`}>
            {thumbnail(uploaded.length+i,<img src={url} alt="" loading="lazy" referrerPolicy="no-referrer"/>)}
            <div className="admin-event-actions">{removePhotoButton({url})}</div>
          </div>)}
        </div>}</PhotoViewer>;
  const galleryIsFull=(event?.gallery_urls?.length||0)>=8;
  // Cancellation invalidates tickets, but the complete registration history
  // remains available. Do not equate history with currently valid tickets.
  const guestHistoryCount=data?.tickets.length??0;
  const guestCount=event?.is_cancelled?guestHistoryCount:(data?.tickets.filter(t=>t.ticket_status==="active").length??0);
  const historyLabel=language==="cs"?"Historie registrací":language==="en"?"Registration history":language==="uk"?"Історія реєстрацій":"История регистраций";
  const historyHint=language==="cs"?"Seznam obsahuje všechny zachované registrace včetně dříve zrušených. Vstupenky na zrušenou akci nejsou platné.":language==="en"?"All retained registrations are shown, including earlier cancellations. Tickets for this cancelled event are invalid.":language==="uk"?"Показано всі збережені реєстрації, зокрема скасовані раніше. Квитки на скасовану подію недійсні.":"Показаны все сохранённые регистрации, включая отменённые ранее. Билеты на отменённое мероприятие недействительны.";
  return <div className="app-shell"><AppHeader/><main className="page">
    <Link href="/admin" className="back-link">{tr("Organizer dashboard")}</Link>
    {loading&&<div className="state-card">{tr("Загрузка…")}</div>}
    {error&&<div className="state-card state-error" role="alert">{error}</div>}
    {notice&&<div className="success-banner" role="status">{notice}</div>}
    {event&&identity&&<>
      <div className="admin-heading tp-event-head">
        <div><span className={event.is_cancelled?"status status-danger":"status status-demo"}>{event.is_cancelled?tr("Cancelled"):`${tr(event.publication?.status==="draft"?"Черновик":event.publication?.status==="scheduled"?"Запланировано":"Опубликовано")}, #${event.id}`}</span>
        <h1>{event.title}</h1><p>{event.location}</p></div>
      </div>
      {event.is_cancelled&&<div className="state-card state-error"><strong>{tr("Причина отмены:")}</strong> {event.cancellation_reason||"-"}</div>}
      <div className="tp-tabs" role="tablist" aria-label={TAB_WORDS[language].overview}>
        {TABS.filter(t=>t!=="moderation"||identity.role==="global_admin").map(t=><button key={t} type="button" role="tab" aria-selected={tab===t} onClick={()=>pickTab(t)}>
          {TAB_WORDS[language][t]}
          {t==="guests"&&data&&<b className="tp-badge">{guestCount}</b>}
        </button>)}
      </div>
      {tab==="overview"&&<div className="tp-tabpanel">
      <div className="tp-quick">
        <div><strong>{event.is_cancelled?(data?guestHistoryCount:"-"):event.registered_count??0}{!event.is_cancelled&&event.max_participants?` / ${event.max_participants}`:""}</strong><span>{event.is_cancelled?historyLabel:tr("Регистрации всего")}</span></div>
        <div><strong>{data?data.tickets.filter(t=>t.checked_in_at).length:"-"}</strong><span>{tr("Пришли по QR")}</span></div>
        <div><strong>{data?data.waitlist.filter(w=>w.status==="waiting").length:"-"}</strong><span>{tr("Ожидают места")}</span></div>
        <div><strong>{event.starts_at?formatDate(event.starts_at,language):"-"}</strong><span>{tr("Дата и время")}</span></div>
      </div>
      <section className="tt-admin-event-toolbar" aria-label={language==="cs"?"Správa akce":language==="ru"?"Управление мероприятием":language==="uk"?"Керування подією":"Event management actions"}>
        <div className="tt-admin-event-toolbar-primary">
          {!event.is_cancelled&&<button type="button" className="button button-primary" disabled={busy} onClick={()=>pickTab("details")}>
            {tr("Редактировать ивент")}
          </button>}
          <Link className="button button-outline" href={`/admin/events/${event.id}/preview`}>{tr("Предпросмотр")}</Link>
          {event.publication?.visible&&<Link className="button button-outline" href={event.invite_url||`/events/${event.id}`}>{language==="ru"?"Страница мероприятия":language==="cs"?"Stránka akce":language==="uk"?"Сторінка події":"Event page"}</Link>}
          <button type="button" className="button button-outline" disabled={busy} onClick={duplicate}>{tr("Копировать ивент")}</button>
        </div>
        <div className="tt-admin-event-toolbar-secondary">
          <button type="button" className="button button-outline" onClick={csv} disabled={busy}>{tr("Export CSV")}</button>
          <Link className="button button-sun" href="/admin/check-in">{tr("Scan QR")}</Link>
          {!event.is_cancelled&&<button type="button" className="button button-outline" disabled={busy} onClick={openCancelDialog}>{tr("Отменить ивент")}</button>}
          <button type="button" className="button button-outline tt-admin-event-delete" disabled={busy}
            onClick={()=>void removeUnusedEvent()}>
            {language==="ru"?"Удалить мероприятие":language==="cs"?"Smazat akci":language==="uk"?"Видалити подію":"Delete event"}
          </button>
        </div>
        <p className="tt-admin-event-delete-hint">{language==="ru"
          ?"Безвозвратное удаление доступно, только если у мероприятия нет регистраций, билетов, платежей и истории отправленных уведомлений."
          :language==="cs"?"Trvalé odstranění je možné pouze bez registrací, vstupenek, plateb a odeslaných oznámení."
          :language==="uk"?"Остаточне видалення можливе лише без реєстрацій, квитків, платежів та надісланих сповіщень."
          :"Permanent deletion requires no registrations, tickets, payments or delivered notification history."}</p>
      </section>
      {!event.is_cancelled&&<section className="panel form-stack">
        <h2>{tr("Публикация мероприятия")}</h2>
        <label>{language==="ru"?"Видимость":language==="cs"?"Viditelnost":language==="uk"?"Видимість":"Visibility"}
          <select value={event.visibility||"public"} disabled={busy} onChange={e=>void changeVisibility(e.target.value as "public"|"link_only")}>
            <option value="public">{language==="ru"?"Публичное (каталог)":language==="cs"?"Veřejné (katalog)":language==="uk"?"Публічне (каталог)":"Public (catalog)"}</option>
            <option value="link_only">{language==="ru"?"Закрытое (по ссылке)":language==="cs"?"Soukromé (přes odkaz)":language==="uk"?"Закрите (за посиланням)":"Private (invitation link)"}</option>
          </select>
        </label>
        {event.visibility==="link_only"&&<div className="state-card" role="status">
          {language==="ru"?"Мероприятие скрыто из каталога и Google. Чтобы открыть его, нужна секретная ссылка. Любой обладатель ссылки может передать её другим.":language==="cs"?"Akce není v katalogu ani ve vyhledávačích. Odkaz může předat kdokoli, kdo jej získá.":language==="uk"?"Подія прихована з каталогу та Google. Кожен, хто має посилання, може ним поділитися.":"Unlisted: only guests with the private invitation link can view or book. Anyone who has the link may share it."}
          {event.invite_url&&<div className="admin-event-actions" style={{marginTop:10}}>
            <button type="button" className="button button-primary" onClick={copyEventLink}>{language==="ru"?"Скопировать приглашение":language==="cs"?"Kopírovat pozvánku":language==="uk"?"Скопіювати запрошення":"Copy invitation link"}</button>
          </div>}
        </div>}
        <p className="form-note">{tr("Статус:")} <strong>{event.publication?.status==="draft"?tr("Черновик"):event.publication?.status==="scheduled"?tr("Запланировано"):tr("Опубликовано")}</strong>. {tr("Новые ивенты скрыты до публикации. Для платных ивентов укажи инструкцию прямой оплаты организатору; подтверждение оплаченных заявок доступно ниже.")}</p>
        {event.publication?.publish_at&&<p>{tr("Автопубликация:")} {new Date(event.publication.publish_at).toLocaleString(localeForLanguage(language))}</p>}
        <div className="admin-event-actions">
          {!event.publication?.visible&&<button type="button" className="button button-primary" disabled={busy} onClick={()=>publication("published")}>{tr("Опубликовать сейчас")}</button>}
          {event.publication?.visible&&<button type="button" className="button button-outline" disabled={busy} onClick={()=>publication("draft")}>{tr("Снять с публикации")}</button>}
        </div>
        {!event.publication?.visible&&<div className="tt-publication-schedule">
          <div className="tt-publication-schedule-fields" role="group" aria-label={tr("Опубликовать автоматически")}>
            <label>{language==="ru"?"Дата публикации":language==="cs"?"Datum zveřejnění":language==="uk"?"Дата публікації":"Publish date"}
              <input type="date" value={scheduleDate} onChange={e=>setScheduleDate(e.target.value)}/>
            </label>
            <label>{language==="ru"?"Время публикации":language==="cs"?"Čas zveřejnění":language==="uk"?"Час публікації":"Publish time"}
              <input type="time" value={scheduleTime} onChange={e=>setScheduleTime(e.target.value)}/>
            </label>
          </div>
          <button type="button" className="button button-outline" disabled={busy||!scheduleAt} onClick={()=>publication("scheduled")}>{tr("Запланировать")}</button>
        </div>}
        {event.publication?.visible&&<div className="admin-event-actions">
          <button type="button" className="button button-outline" onClick={copyEventLink}>{tr("Копировать ссылку")}</button>
          <button type="button" className="button button-sun" onClick={()=>void downloadPromotionQR()}>{tr("Скачать QR для афиши")}</button>
        </div>}
      </section>}
      </div>}
      {tab==="details"&&<div className="tp-tabpanel">
      {event.is_cancelled&&<div className="state-card">{tr("Cancelled")}</div>}
      {!event.is_cancelled&&<form className="panel form-stack" onSubmit={saveChanges}>
        <h2>{tr("Редактировать информацию")}</h2>
        <label>{tr("Название")}<input value={title} required onChange={e=>setTitle(e.target.value)}/></label>
        <label>{tr("Организатор")}<input value={organizer} onChange={e=>{setOrganizer(e.target.value);setOrganizerUrl("");}}/></label>
        <label>{language==="cs"?"Oficiální web pořadatele (nepovinné)":"Official organizer website (optional)"}<input type="url" inputMode="url" value={organizerUrl} onChange={e=>setOrganizerUrl(e.target.value)} placeholder="https://…" maxLength={2048}/>
          <small className="tp-field-hint">{language==="cs"?"Zveřejněný profil pořadatele má přednost. Jinak zadejte skutečný veřejný web pořadatele, nikoli web místa konání.":"A published organizer profile takes precedence. Otherwise enter the organizer’s real public website, not the venue website."}</small>
        </label>
        {!event.organizer_profile&&!organizerUrl.trim()&&<p className="form-note">{language==="cs"?"SEO: Google doporučuje odkaz na pořadatele. Doplňte veřejný web nebo zveřejněte profil pořadatele.":"SEO: Google recommends an organizer link. Add a public website or publish the organizer profile."}</p>}
        <label>{tr("Адрес или место проведения")}<input value={location} onChange={e=>setLocation(e.target.value)}/>
          <small className="tp-field-hint">{tr("Площадка и улица с номером дома, например: Nerd Alert, Bulharská 924/26. По адресу Google покажет ивент на карте.")}</small></label>
        <label>{tr("Город")}<input value={city} maxLength={100} onChange={e=>setCity(e.target.value)}/></label>
        <label>{tr("Ссылка на площадку")}<input type="url" inputMode="url" value={venueUrl} onChange={e=>setVenueUrl(e.target.value)} placeholder="https://…"/>
          <small className="tp-field-hint">{tr("Сайт, Instagram или страница места на карте. Гости увидят кнопку «Сайт площадки» на странице ивента.")}</small></label>
        <label>{tr("Описание")}<textarea rows={5} value={description} onChange={e=>setDescription(e.target.value)}/></label>
        <OrganizerRules/>
        <label>{language==="cs"?"Fotografie akce ze zařízení":"Event photos from your device"}
          <input type="file" multiple accept="image/*" disabled={busy||galleryIsFull}
            onChange={e=>{void uploadPhotos(e.target.files);e.currentTarget.value="";}}/>
          <small className="tp-field-hint">{language==="cs"?"Vyberte až 8 fotek z telefonu nebo počítače. Fotografie se nahrají hned a již uložené zůstanou zachované.":"Choose up to 8 photos from your phone or computer. Photos upload immediately; existing photos are kept."}</small>
        </label>
        <p className="form-note" role="status">{language==="cs"?`Fotografie v galerii: ${event.gallery_urls?.length||0} / 8`:`Photos in gallery: ${event.gallery_urls?.length||0} / 8`}{upload?` · ${upload.done}/${upload.total}`:""}</p>
        {gallery}
        <label>{tr("Видео (YouTube/Vimeo)")}<input type="url" value={video} onChange={e=>setVideo(e.target.value)} placeholder="https://www.youtube.com/watch?v=…"/></label>
        <div className="two-col"><label>{tr("Дата и время")}<input type="datetime-local" required value={startsAt} onChange={e=>setStartsAt(e.target.value)}/></label>
          <label>{tr("Количество мест")}<input type="number" min="1" value={capacity} onChange={e=>setCapacity(e.target.value)}/></label></div>
        <div className="two-col">
          <label>{tr("Цена")}<input type="number" min="0" step="0.01" value={price} onChange={e=>setPrice(e.target.value)} required/></label>
          <label>{tr("Валюта")}<select value={currency} onChange={e=>setCurrency(e.target.value)}>
            <option value="CZK">CZK</option><option value="EUR">EUR</option><option value="USD">USD</option>
          </select></label>
        </div>
        <p className="form-note">{language==="cs"?"Registrace na placené akce vydá vstupenku ihned, platbu TicketTreat nevybírá ani nepotvrzuje.":language==="en"?"Registration for priced events issues a ticket immediately. TicketTreat does not collect or confirm payment.":language==="uk"?"На платну подію квиток видається відразу; TicketTreat не приймає і не підтверджує оплату.":"На платное мероприятие билет выдаётся сразу; TicketTreat не принимает и не подтверждает оплату."}</p>
        <fieldset className="event-language-fieldset"><legend>{tr("Категории")}</legend>
        <p className="tp-field-hint">{tr("По ним гости фильтруют афишу на главной. Можно выбрать несколько.")}</p>
        <div className="event-language-options">
          {categories.filter(category=>category.active||tags.includes(category.key)).map(category=><label className="event-language-option" key={category.key}>
            <input type="checkbox" checked={tags.includes(category.key)} onChange={e=>setTags(s=>e.target.checked?[...s,category.key]:s.filter(x=>x!==category.key))}/>
            <span className="event-language-flag" aria-hidden="true"><TagIcon tag={category.key}/></span>
            <span className="event-language-name">{categoryLabel(category,language)}{!category.active?` (${language==="cs"?"archivováno":"archived"})`:""}</span>
          </label>)}
        </div></fieldset>
        <fieldset className="event-language-fieldset"><legend>{tr("Языки")}</legend>
        <div className="event-language-options">
          {([["en","🇬🇧","English"],["cs","🇨🇿","Čeština"],["ru","🇷🇺","Русский"],["uk","🇺🇦","Українська"]] as const).map(([id,flag,name])=>
            <label className="event-language-option" key={id}>
              <input type="checkbox" checked={languages.includes(id)}
                onChange={e=>setLanguages(s=>e.target.checked?[...s,id]:s.filter(x=>x!==id))}/>
              <span className="event-language-flag" aria-hidden="true">{flag}</span>
              <span className="event-language-name">{name}</span>
            </label>)}
        </div></fieldset>
        <label>{language==="cs"?"Nový plakát ze zařízení (nepovinné)":"New poster from your device (optional)"}<input ref={posterInputRef} type="file" accept="image/*" disabled={busy}
          onChange={e=>{
            const file=e.target.files?.[0]||null;
            setPosterStatus("");setPosterError("");
            if(file&&(file.size>25*1024*1024||(file.type&&!file.type.startsWith("image/")))){
              setError(file.size>25*1024*1024?(language==="cs"?"Obrázek přesahuje 25 MB.":"Image exceeds 25 MB."):(language==="cs"?"Vyberte fotografii.":"Choose an image."));
              setPosterError(file.size>25*1024*1024?(language==="cs"?"Obrázek přesahuje 25 MB.":"Image exceeds 25 MB."):(language==="cs"?"Vyberte fotografii.":"Choose an image."));
              e.currentTarget.value="";setPoster(null);return;
            }
            setError("");setPoster(file);
            if(file)setPosterStatus(language==="cs"?"Soubor je vybraný. Klikněte na Uložit změny.":"File selected. Click Save changes to upload it.");
          }}/>
          <small className="tp-field-hint">{tr("Размер постера: 1080×1350 px (вертикальный 4:5), минимум 800×1000 px. Важное держите в центре, в ленте края могут обрезаться. Цвета остаются как в файле.")}</small></label>
        {(posterPreview||event.image_url)&&<PosterViewer src={posterPreview||event.image_url!}><img src={posterPreview||event.image_url!} alt={posterPreview?"Selected event poster":"Event poster"} className="event-poster-preview" style={{objectFit:"contain",height:"auto",maxHeight:520}}/></PosterViewer>}
        {poster&&<p className="form-note"><strong>{poster.name} · {(poster.size/1024/1024).toFixed(2)} MB</strong><br/>{language==="cs"?"Náhled nového plakátu. Pro zveřejnění klikněte na Uložit změny.":"New poster preview. Click Save changes to publish it."}</p>}
        {poster?<button className="button button-outline" type="button" disabled={busy} onClick={()=>{
          setPoster(null);setPosterStatus("");setPosterError("");
          if(posterInputRef.current)posterInputRef.current.value="";
        }}>{language==="cs"?"Zrušit výběr plakátu":"Discard selected poster"}</button>:(event.image_url||event.telegram_photo_file_id)&&removePosterButton}
        {posterStatus&&<p role="status" className="success-banner">{posterStatus}</p>}
        {posterError&&<p role="alert" className="error-banner">{posterError}</p>}
        <button className="button button-primary" disabled={busy}>{busy?tr("Сохраняем…"):tr("Сохранить изменения")}</button>
      </form>}
      </div>}
      {tab==="media"&&<div className="tp-tabpanel">
      {(event.image_url||event.telegram_photo_file_id)&&<section className="panel form-stack">
        <h2>{tr("Постер")}</h2>
        {event.image_url&&<PosterViewer src={event.image_url}><img src={event.image_url} alt="" className="event-poster-preview"/></PosterViewer>}
        {!event.is_cancelled&&removePosterButton}
        <p className="form-note">{tr("Новый постер загружается на вкладке «Описание».")}</p>
      </section>}
      {!event.is_cancelled&&<section className="panel form-stack tt-gal">
        <div className="tt-gal-head">
          <h2>{tr("Фотогалерея мероприятия")}</h2>
          <span className="tt-gal-count">{event.gallery_urls?.length||0}/8</span>
        </div>
        <label className={`tt-gal-drop${dropActive?" is-over":""}${upload?" is-busy":""}`}
          onDragOver={e=>{e.preventDefault();if(!busy)setDropActive(true);}}
          onDragLeave={()=>setDropActive(false)}
          onDrop={e=>{e.preventDefault();setDropActive(false);if(!busy)void uploadPhotos(e.dataTransfer.files);}}>
          <input type="file" accept="image/*" multiple disabled={busy||galleryIsFull}
            onChange={e=>{void uploadPhotos(e.target.files);e.currentTarget.value="";}}/>
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="4"/><circle cx="9" cy="9" r="2"/><path d="m21 15-4-4-9 9"/></svg>
          <strong>{upload?tr("Загружаем {done} из {total}…").replace("{done}",String(upload.done)).replace("{total}",String(upload.total))
            :galleryIsFull?tr("В галерее уже 8 фото. Удали одно, чтобы добавить новое."):tr("Перетащи фото сюда или нажми, чтобы выбрать")}</strong>
          <small>{tr("Подойдут любые фото с телефона или камеры, размер уменьшим сами. Лучше всего смотрятся горизонтальные.")}</small>
          {upload&&<span className="tt-gal-progress" aria-hidden="true"><i style={{width:`${Math.max(6,upload.done/upload.total*100)}%`}}/></span>}
        </label>
        {gallery}
      </section>}
      </div>}
      <dialog ref={cancelDialogRef} className="tt-event-cancel-dialog" aria-labelledby="tt-event-cancel-title"
        aria-describedby="tt-event-cancel-description" onClose={()=>setShowCancel(false)}>
        <form className="form-stack" onSubmit={cancel}>
          <span className="status status-danger">#{event.id}, {tr("Отмена ивента")}</span>
          <h2 id="tt-event-cancel-title">{tr("Отмена ивента")}</h2>
          <p id="tt-event-cancel-description">{tr("Ты собираешься отменить")} <strong>{event.title}</strong>. {tr("Новые регистрации закроются, действующие билеты будут аннулированы, а уведомления подтверждённым владельцам билетов будут поставлены в очередь.")} {tr("Это действие нельзя отменить через панель организатора.")}</p>
          <label>{tr("Причина отмены")} <span className="tt-cancel-required">{tr("(обязательно, минимум 8 символов)")}</span>
            <textarea required minLength={8} maxLength={1000} rows={4} autoFocus
              value={reason} onChange={e=>{setReason(e.target.value);setCancelError("");}}
              placeholder={tr("Например: Организатор вынужден отменить мероприятие из-за…")}/>
          </label>
          <small className="tt-cancel-counter">{reason.trim().length}/1000 {tr("символов")}</small>
          {cancelError&&<div className="state-card state-error" role="alert">{cancelError}</div>}
          <div className="tt-event-cancel-actions">
            <button type="button" className="button button-outline" disabled={busy}
              onClick={()=>setShowCancel(false)}>{tr("Закрыть")}</button>
            <button type="submit" className="button button-primary" disabled={busy||reason.trim().length<8}>
              {busy?tr("Отменяем мероприятие…"):tr("Подтвердить отмену")}
            </button>
          </div>
        </form>
      </dialog>
      {tab==="analytics"&&<div className="tp-tabpanel">
      {!pilotInsights&&<div className="state-card">{tr("Нет регистраций.")}</div>}
      {pilotInsights&&<section className="panel form-stack">
        <h2>{tr("Аналитика посещаемости")}</h2>
        <div className="stats-grid">
          <div className="stat-card"><strong>{pilotInsights.registered}</strong><span>{tr("Регистрации всего")}</span></div>
          <div className="stat-card"><strong>{pilotInsights.occupancy_percent??"-"}%</strong><span>{tr("Заполненность")}</span></div>
          <div className="stat-card"><strong>{pilotInsights.checked_in}</strong><span>{tr("Пришли по QR")}</span></div>
          <div className="stat-card"><strong>{pilotInsights.no_show??"-"}</strong><span>{pilotInsights.event_finished?tr("Итоговый no-show"):tr("No-show после окончания")}</span></div>
          <div className="stat-card"><strong>{pilotInsights.waitlist}</strong><span>{tr("Ожидают места")}</span></div>
          <div className="stat-card"><strong>{pilotInsights.cancelled_tickets}</strong><span>{tr("Отмены")}</span></div>
        </div>
        <h3>{tr("Источники регистраций")}</h3>
        <div className="pilot-analytics-bars">
          {pilotInsights.channels.length?pilotInsights.channels.map(c=>
            <div className="pilot-bar-row" key={c.source}>
              <span>{c.source.toLowerCase().includes("telegram")?(language==="cs"?"Dřívější registrace":"Legacy registrations"):c.source}</span><div className="pilot-bar-track"><div style={{
                width:`${100*c.registrations/Math.max(1,...pilotInsights.channels.map(v=>v.registrations))}%`
              }}/></div><strong>{c.registrations}</strong>
            </div>):<p>{tr("Пока нет данных по источникам.")}</p>}
        </div>
        <h3>{tr("Регистрации по дням (до 90 дат)")}</h3>
        {pilotInsights.daily_bookings.length===0?<p>{tr("Нет регистраций.")}</p>:
          <div className="pilot-analytics-bars">{pilotInsights.daily_bookings.map(day=>
            <div className="pilot-bar-row" key={day.date}><span>{day.date}</span>
              <div className="pilot-bar-track"><div style={{width:`${100*day.count/Math.max(1,...pilotInsights.daily_bookings.map(x=>x.count))}%`}}/></div>
              <strong>{day.count}</strong>
            </div>)}</div>}
        <p className="form-note">{tr("Старые записи Telegram учитываются во вместимости, но не во всех QR-метриках.")}</p>
      </section>}
      </div>}
      {tab==="notify"&&<div className="tp-tabpanel">
      {!event.is_cancelled&&<section className="panel form-stack">
        <h2>{tr("Правила бесплатной регистрации")}</h2>
        <label>{tr("Закрыть регистрацию за N минут до начала (0 = до старта)")}
          <input type="number" min={0} max={10080}
            value={pilotSettings.signup_cutoff_minutes}
            onChange={e=>setPilotSettings(s=>({...s,signup_cutoff_minutes:Number(e.target.value)}))}/>
        </label>
        <ReminderEditor minutes={pilotSettings.reminder_minutes}
          onChange={value=>setPilotSettings(current=>({...current,reminder_minutes:value}))}
          message={reminderMessage} onMessageChange={setReminderMessage} language={language}/>
        <label>{tr("Продолжительность ивента (минуты для окончательной статистики no-show)")}
          <input type="number" min={15} max={1440} step={15} value={pilotSettings.event_duration_minutes||180}
            onChange={e=>setPilotSettings(s=>({...s,event_duration_minutes:Number(e.target.value)}))}/>
        </label>
        <label>{tr("Предложение места из waitlist")}
          <select value={pilotSettings.waitlist_offer_minutes||0}
            onChange={e=>setPilotSettings(s=>({...s,waitlist_offer_minutes:Number(e.target.value)}))}>
            <option value={0}>{tr("Автоматически выдавать билет (совместимый режим)")}</option>
            <option value={15}>{tr("Предложение на 15 минут")}</option>
            <option value={30}>{tr("Предложение на 30 минут")}</option>
            <option value={60}>{tr("Предложение на 1 час")}</option>
            <option value={120}>{tr("Предложение на 2 часа")}</option>
            <option value={1440}>{tr("Предложение на сутки")}</option>
          </select>
        </label>
        <p className="form-note">{tr("В режиме предложения место удерживается для следующего участника до принятия или истечения срока. Требуется включённый воркер истечения сроков в Railway.")}</p>
        <p className="form-note">{tr("Письма отправляются только подтверждённым владельцам билетов, после включения Resend. Пропущенные интервалы не рассылаются задним числом.")}</p>
        <button className="button button-primary" type="button" disabled={busy||!pilotSettings.reminder_minutes.length}
          onClick={savePilotPolicy}>{tr("Сохранить правила и напоминания")}</button>
      </section>}
      </div>}
      {tab==="guests"&&<div className="tp-tabpanel">
      <section className="panel form-stack">
        <h2>{tr("Персонал для проверки билетов")}</h2>
        <p className="form-note">{tr("Можно назначить подтверждённый TicketTreat-аккаунт только на QR check-in этого мероприятия. Управление ивентом и экспорт участников остаются закрыты.")}</p>
        <p className="form-note">{staffCopy.instructions} <Link href="/admin/check-in">/admin/check-in</Link></p>
        <label>{tr("Email сотрудника")}<input type="email" value={staffEmail} onChange={e=>setStaffEmail(e.target.value)} placeholder="staff@example.com"/></label>
        <button type="button" className="button button-outline" disabled={busy||!staffEmail.includes("@")} onClick={addCheckinStaff}>{tr("Выдать доступ")}</button>
        {pilotStaff.map(staff=><div className="participant-row" key={staff.account_id}>
          <div><strong>{staff.email}</strong><small>{tr("Аккаунт #")}{staff.account_id}</small></div>
          <button className="button button-outline" type="button" disabled={busy}
            onClick={()=>sendCheckinInstructions(staff.account_id)}>{staffCopy.resend}</button>
          <button className="button button-outline" type="button" disabled={busy}
            onClick={()=>removeCheckinStaff(staff.account_id)}>{tr("Отозвать")}</button>
        </div>)}
      </section>
      </div>}
      {tab==="notify"&&<div className="tp-tabpanel">
      <section className="panel form-stack">
        <h2>{tr("Уведомления участникам")}</h2>
        <Link href={`/admin/broadcasts?event_id=${eventId}`} className="button button-outline">{tr("Рассылка участникам этого ивента")}</Link>
        <p>{tr("С подтверждённым email и действующим билетом:")} <strong>{emailStatus?.verified_ticket_holders??"-"}</strong></p>
        <p className="form-note">{emailStatus?.email_enabled?
          tr("Отправка подключена. Зарегистрированные пользователи получают письма с билетами, напоминаниями и важными изменениями."):
          tr("Отправка отключена до подтверждения домена и настройки Resend. Новые письма пока не отправляются.")}</p>
        {emailStatus&&<>
          <div className="stats-grid" aria-label={tr("Статус служебных уведомлений")}>
            <div className="stat-card">
              <strong>Email</strong>
              <span>{tr("Доставлено провайдеру:")} {emailStatus.message_states.sent||0}</span>
              <span>{tr("В очереди:")} {emailStatus.message_states.pending||0}, {tr("Ошибок:")} {emailStatus.message_states.failed||0}</span>
            </div>
            <div className="stat-card">
              <strong>{language==="cs"?"Dřívější kanál":"Previous channel"}</strong>
              <span>{tr("Зарегистрированных получателей:")} {emailStatus.telegram_recipients??0}</span>
              <span>{tr("Отправлено:")} {emailStatus.telegram_message_states?.sent||0}, {tr("В очереди:")} {emailStatus.telegram_message_states?.pending||0}, {tr("Ошибок:")} {emailStatus.telegram_message_states?.failed||0}</span>
              <span>{emailStatus.telegram_enabled?tr("Канал подключён. Напоминания отправляются по расписанию."):tr("Канал сейчас не настроен.")}</span>
            </div>
          </div>
          <p className="form-note">{tr("В Telegram бот может написать только тем, кто ранее открыл чат с TicketTreat. Подтверждения входа и пароли по этому каналу не отправляются.")}</p>
        </>}
        {!event.is_cancelled&&event.publication?.visible&&<section className="form-stack">
          <h3>{tr("Служебное сообщение по мероприятию")}</h3>
          <label>{tr("Тип уведомления")}<select value={announcementCategory} onChange={e=>
            setAnnouncementCategory(e.target.value as "access"|"logistics"|"schedule")}>
            <option value="access">{tr("Инструкция по входу")}</option>
            <option value="logistics">{tr("Как добраться / организационная информация")}</option>
            <option value="schedule">{tr("Уточнение программы")}</option>
          </select></label>
          <label>{tr("Текст для подтверждённых участников")}
            <textarea rows={4} maxLength={1000} minLength={20} value={announcementText}
              onChange={e=>setAnnouncementText(e.target.value)}
              placeholder={tr("Например: Вход с боковой стороны здания. Покажите QR-билет на входе.")}/>
          </label>
          <button className="button button-outline" type="button"
            disabled={busy||announcementText.trim().length<20||!emailStatus?.email_enabled}
            onClick={sendOperationalNotice}>{tr("Отправить служебное сообщение")}</button>
          <small>{tr("Не более двух сообщений в сутки на ивент. Только действующие подтверждённые билеты, не маркетинговая рассылка.")}</small>
        </section>}
        <p className="form-note">{tr("Список адресов участников доступен через Export CSV. Рекламные массовые письма не отправляются без отдельного согласия.")}</p>
      </section>
      </div>}
      {tab==="moderation"&&<div className="tp-tabpanel">
      {identity.role==="global_admin"&&<section className="panel form-stack">
        <h2>{tr("Глобальная модерация")}</h2>
        <p>{tr("Владелец ивента:")} {event.owner_account_id==null?tr("не назначен"):`${tr("Аккаунт #")}${event.owner_account_id}`}</p>
        <label>{tr("Назначить организатора")}
          <select value={owner} onChange={e=>setOwner(e.target.value)}>
          <option value="">{tr("Выбери организатора")}</option>
          {organizers.map(x=><option key={x.account_id} value={x.account_id}>{x.name} ({x.email})</option>)}
          </select>
        </label>
        <button type="button" className="button button-primary" disabled={busy||!owner} onClick={assign}>{tr("Сохранить владельца")}</button>
        <h3>{tr("История модерации")}</h3>
        {!audit.length&&<small>{tr("Нет действий")}</small>}
        {audit.map((a,i)=><div className="participant-row" key={i}>
          <div><strong>{({
            create:{ru:"Создание",uk:"Створення",cs:"Vytvoření",en:"Created"},
            cancel:{ru:"Отмена",uk:"Скасування",cs:"Zrušení",en:"Cancelled"},
            publish:{ru:"Публикация",uk:"Публікація",cs:"Zveřejnění",en:"Published"},
            unpublish:{ru:"Снятие с публикации",uk:"Зняття з публікації",cs:"Stažení z publikace",en:"Unpublished"},
            update:{ru:"Изменение",uk:"Зміна",cs:"Úprava",en:"Updated"}
          } as Record<string,Record<string,string>>)[a.action]?.[language]||a.action}</strong><small>{tr("Организатор")} #{a.actor_account_id}</small><small>{a.details}</small></div>
          <small>{new Date(a.at).toLocaleString(localeForLanguage(language))}</small>
        </div>)}
      </section>}
      </div>}
      {tab==="guests"&&<div className="tp-tabpanel">
      <dialog ref={removeDialogRef} className="tt-event-cancel-dialog tt-participant-remove-dialog"
        aria-labelledby="tt-participant-remove-title"
        onClose={()=>{setRemoveTarget(null);setRemoveReason("");setRemoveError("");}}>
        <form className="form-stack" onSubmit={confirmRemoveParticipant}>
          <h2 id="tt-participant-remove-title">{language==="cs"?"Odebrat hosta":language==="en"?"Remove participant":language==="uk"?"Видалити учасника":"Отписать участника"}</h2>
          <p>{language==="cs"?"Vybraný host:":language==="en"?"Selected guest:":language==="uk"?"Обраний учасник:":"Выбранный участник:"} <strong>{removeTarget?.name}</strong></p>
          <p>{removeTarget?.kind==="ticket"
            ?language==="cs"?"Registrace bude zrušena, vstupenka zneplatněna a volné místo nabídnuto čekajícím hostům. Záznam zůstane v historii.":language==="en"?"The registration will be cancelled, the QR ticket invalidated and the place made available to waiting guests. Audit history is kept.":language==="uk"?"Реєстрацію буде скасовано, QR-квиток анульовано, а місце звільнено для черги. Історія залишиться.":"Регистрация будет отменена, QR-билет аннулирован, а место освобождено для очереди. История сохранится."
            :language==="cs"?"Host bude odebrán z čekací listiny. Historie zůstane zachována.":language==="en"?"The guest will be removed from the waitlist. History is retained.":language==="uk"?"Учасника буде видалено з черги. Історія збережеться.":"Гость будет удалён из листа ожидания. История сохранится."}</p>
          {removeTarget?.paid&&<p className="form-note">{language==="cs"?"Vstupenku můžete zrušit bez ověření platby. Peníze TicketTreat nevrací; platbu a případné vrácení řešíte přímo s hostem.":language==="en"?"You can cancel this ticket without checking payment. TicketTreat does not refund money; any payment or refund is handled directly with the guest.":language==="uk"?"Квиток можна скасувати без перевірки оплати. TicketTreat не повертає гроші; питання оплати вирішуються безпосередньо з гостем.":"Билет можно отменить без проверки оплаты. TicketTreat не возвращает деньги; оплату и возможный возврат организатор решает напрямую с гостем."}</p>}
          <label>{language==="cs"?"Důvod (min. 8 znaků)":language==="en"?"Reason (at least 8 characters)":language==="uk"?"Причина (від 8 символів)":"Причина (минимум 8 символов)"}
            <textarea required rows={3} minLength={8} maxLength={500} value={removeReason}
              onChange={ev=>{setRemoveReason(ev.target.value);setRemoveError("");}}/>
          </label>
          {removeError&&<div className="state-card state-error" role="alert">{removeError}</div>}
          <div className="tt-event-cancel-actions">
            <button className="button button-outline" type="button" disabled={busy}
              onClick={()=>removeDialogRef.current?.close()}>{language==="cs"?"Zpět":language==="en"?"Keep registration":language==="uk"?"Назад":"Не удалять"}</button>
            <button className="button button-primary" type="submit"
              disabled={busy||removeReason.trim().length<8}>{busy
                ?language==="cs"?"Ukládám…":language==="en"?"Removing…":language==="uk"?"Видалення…":"Удаляем…"
                :language==="cs"?"Odebrat hosta":language==="en"?"Remove guest":language==="uk"?"Видалити":"Отписать"}</button>
          </div>
        </form>
      </dialog>
      {data&&<>
        <div className="stats-grid">
          <div className="stat-card"><strong>{guestCount}</strong><span>{event.is_cancelled?historyLabel:tr("Билеты")}</span></div>
          <div className="stat-card"><strong>{data.tickets.filter(t=>t.checked_in_at).length}</strong><span>{tr("Checked in")}</span></div>
          <div className="stat-card"><strong>{data.waitlist.filter(w=>w.status==="waiting").length}</strong><span>{tr("Waitlist")}</span></div>
        </div>
        <section className="panel">
          <h2>{event.is_cancelled?historyLabel:tr("Участники")}</h2>
          {event.is_cancelled&&<p className="form-note">{historyHint}</p>}
          {!event.is_cancelled&&<form onSubmit={admitByPrintedCode} className="tt-printed-code-form">
            <label htmlFor="tt-printed-code">{language==="cs"?"Přijmout podle kódu":language==="uk"?"Прийняти за кодом":language==="en"?"Admit by ticket code":"Принять по коду"}</label>
            <div className="tt-printed-code-inputs">
              <input id="tt-printed-code" type="text" autoCapitalize="characters" autoComplete="off" spellCheck={false}
                placeholder="TT-7A3D5C9E2B" maxLength={32} value={manualCode} onChange={event=>{setManualCode(event.target.value);setCodeError("");}}/>
              <button className="button button-primary" type="submit" disabled={busy||!manualCode.trim()}>
                {language==="cs"?"Přijmout vstupenku":language==="uk"?"Прийняти квиток":language==="en"?"Admit ticket":"Принять билет"}
              </button>
            </div>
            <small>{language==="cs"?"Mezery, velikost písmen a záměny O/0, I/1 nevadí.":language==="uk"?"Пробіли, регістр і плутанина O/0, I/1 не заважають.":language==="en"?"Spaces, letter case and O/0 or I/1 do not matter.":"Пробелы, регистр и путаница O/0 или I/1 не мешают."}</small>
            {codeError&&<p className="tt-code-error" role="alert">{codeError}</p>}
          </form>}
          <div className="participant-list">
          {!data.tickets.length&&<p>{tr("Пока нет билетов.")}</p>}
          {data.tickets.map(ticket=><div className="participant-row" key={ticket.id}>
            <div><strong>{ticket.guest?.first_name} {ticket.guest?.last_name}</strong>
              <small>{ticket.guest?.email}</small><small>{ticket.code}, {ticket.payment_provider==="registration_only"?(language==="cs"?"Registrace (platba neověřena)":language==="en"?"Registered (payment not verified)":language==="uk"?"Записано (оплату не перевірено)":"Записан (оплата не проверена)"):ticket.payment_status === "paid"?tr("Paid"):ticket.payment_status === "not_required"?tr("Free"):ticket.payment_status === "pending"?tr("Ожидает оплаты"):ticket.payment_status}</small>
              {ticket.ticket_status==="cancelled"&&!["free","legacy_free","registration_only","demo"].includes(ticket.payment_provider)&&
                <small>{language==="cs"?"Externí platba: případné vrácení peněz řešte ručně":language==="en"?"External payment: verify any refund manually":language==="uk"?"Зовнішня оплата: перевірте можливе повернення коштів вручну":"Внешняя оплата: проверь возможный возврат вручную"}</small>}</div>
            <div className="participant-actions">
              <span className={event.is_cancelled||ticket.ticket_status==="cancelled"?"status status-danger":ticket.checked_in_at?"status status-success":"status status-demo"}>
                {event.is_cancelled||ticket.ticket_status==="cancelled"?tr("Cancelled"):ticket.checked_in_at?tr("Checked in"):(language==="cs"?"Registrován":language==="en"?"Registered":language==="uk"?"Записано":"Записан")}</span>
              {!event.is_cancelled&&ticket.ticket_status==="active"&&!ticket.checked_in_at&&<>
                <span className="status status-muted">{tr("Awaiting QR scan")}</span>
                <button className="button button-outline" type="button" disabled={busy}
                  onClick={()=>manualCheckIn(ticket.id,[ticket.guest?.first_name,ticket.guest?.last_name].filter(Boolean).join(" ")||`#${ticket.id}`)}>{tr("Отметить вручную")}</button>
                <button className="button button-outline tt-remove-attendee-button" type="button" disabled={busy}
                  onClick={()=>askRemoveParticipant("ticket",ticket.id,
                    [ticket.guest?.first_name,ticket.guest?.last_name].filter(Boolean).join(" ")||`#${ticket.id}`,
                    !["free","legacy_free","registration_only","demo"].includes(ticket.payment_provider))}>
                  {language==="cs"?"Odebrat z akce":language==="en"?"Remove from event":language==="uk"?"Відписати":"Отписать от ивента"}
                </button>
              </>}
            </div>
          </div>)}
        </div></section>
        <section className="panel"><h2>{tr("Лист ожидания")}</h2>
          {!data.waitlist.length&&<p>{tr("Пока пусто.")}</p>}
          {data.waitlist.filter(w=>event.is_cancelled||w.status==="waiting"||w.status==="offered").map(w=><div key={w.id} className="participant-row">
            <strong>{w.guest.first_name} {w.guest.last_name}</strong>
            <div className="participant-actions">
              <span className="status status-muted">{event.is_cancelled?(language==="cs"?"Historický záznam":language==="en"?"Historical entry":language==="uk"?"Історичний запис":"Историческая запись"):w.status==="offered"
                ?language==="cs"?"Nabídnuto":language==="en"?"Place offered":language==="uk"?"Місце запропоновано":"Место предложено"
                :tr("Waiting")}</span>
              {!event.is_cancelled&&<button className="button button-outline tt-remove-attendee-button" type="button" disabled={busy}
                onClick={()=>askRemoveParticipant("waitlist",w.id,[w.guest.first_name,w.guest.last_name].filter(Boolean).join(" ")||`#${w.id}`)}>
                {language==="cs"?"Odebrat z čekací listiny":language==="en"?"Remove from waitlist":language==="uk"?"Видалити з черги":"Убрать из ожидания"}
              </button>}
            </div>
          </div>)}
        </section>
      </>}
      </div>}
    </>}
  </main></div>;
}
