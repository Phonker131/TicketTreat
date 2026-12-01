"use client";

import {PhotoViewer, PosterViewer} from "./PhotoViewer";
import {EventBookingBar} from "./EventBookingBar";
import {PosterArt} from "@/components/premium/PosterArt";
import Link from "next/link";
import { useParams,useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { useLanguage } from "@/components/LanguageProvider";
import {userFacingError} from "@/lib/user-facing-errors";
import { getEvent,getBookingConfig,getManageEvent,getDemoTickets } from "@/lib/api";
import {getWebToken,restoreGuest,getVerifiedTelegramSession} from "@/lib/session";
import {downloadCalendar,mapQuery} from "@/lib/event-actions";
import { CONSENT_EVENT,hasExternalMediaConsent,openCookieSettings } from "@/lib/cookie-consent";
import { formatDate, formatPrice } from "@/lib/format";
import { LANGUAGE_NAMES, t } from "@/lib/i18n";
import {eventTags} from "@/lib/event-tags";
import {useEventTranslation} from "@/lib/use-event-translation";
import {useEventCategories,categoryFor,categoryLabel} from "@/lib/event-categories";
import type { TicketTreatEvent } from "@/lib/types";
import {PageFaq} from "@/components/premium/PageFaq";
import {dateParts} from "@/components/premium/EventLists";
import {EventOrganizerChat} from "@/components/EventChatClient";
import {RewardsPlate} from "@/components/premium/RewardsPlates";

type EventTicketLookup={
  eventId:number;
  status:"loading"|"ready"|"error";
  owned:{ticketId:number|null;pending:boolean}|null;
};

export function EventDetailClient({preview=false,initialEvent=null}:{preview?:boolean;initialEvent?:TicketTreatEvent|null}) {
  const params = useParams<{id: string}>();
  const query=useSearchParams();
  const invite=query.get("invite");
  const inviteToken=invite&&/^[A-Za-z0-9_-]{43}$/.test(invite)?invite:null;
  const inviteQuery=inviteToken?`invite=${encodeURIComponent(inviteToken)}`:"";
  const source=(query.get("utm_source")||query.get("ref")||"").toLowerCase();
  const attributed=/^[a-z0-9_-]{1,40}$/.test(source)?`&utm_source=${encodeURIComponent(source)}`:"";
  const {language} = useLanguage();
  const categories=useEventCategories();
  const previewWords={
    en:{manage:"Manage event",title:"Preview: only the organizer can see this.",published:"This event is also published.",draft:"This draft is not visible to guests and does not accept registrations.",card:"Event preview",cardInfo:"Registration is unavailable in preview mode. Publish the event in the dashboard to open registration.",showMap:"Show map",hideMap:"Hide map",mapTitle:"Event venue map"},
    cs:{manage:"Spravovat akci",title:"Náhled: viditelný pouze pořadateli.",published:"Akce je také zveřejněna.",draft:"Tento koncept není viditelný hostům a nepřijímá registrace.",card:"Náhled akce",cardInfo:"Registrace není v náhledu dostupná. Zveřejněte akci ve správě, aby se hosté mohli registrovat.",showMap:"Zobrazit mapu",hideMap:"Skrýt mapu",mapTitle:"Mapa místa konání"},
    ru:{manage:"Управление ивентом",title:"Предпросмотр: доступен только организатору.",published:"Ивент также опубликован.",draft:"Черновик пока не виден гостям и не принимает регистрации.",card:"Предпросмотр карточки",cardInfo:"Регистрация в режиме предпросмотра недоступна. Чтобы открыть её для гостей, опубликуй мероприятие в админке.",showMap:"Показать карту",hideMap:"Скрыть карту",mapTitle:"Карта места проведения"},
    uk:{manage:"Керування подією",title:"Попередній перегляд: доступний лише організатору.",published:"Подію також опубліковано.",draft:"Чернетку ще не видно гостям, і вона не приймає реєстрації.",card:"Попередній перегляд події",cardInfo:"Реєстрація в режимі попереднього перегляду недоступна. Опублікуй подію в панелі організатора.",showMap:"Показати карту",hideMap:"Сховати карту",mapTitle:"Карта місця проведення"}
  }[language];
  const [loadedEvent, setEvent] = useState<TicketTreatEvent | null>(null);
  const event = preview ? loadedEvent : initialEvent ?? loadedEvent;
  const {title,description}=useEventTranslation(event,true,!preview);
  const [error, setError] = useState<string | null>(null);
  const [demoPayments,setDemoPayments]=useState(false);
  const [mapOpen,setMapOpen]=useState(false);
  const [shareNotice,setShareNotice]=useState("");
  const [mapConsent,setMapConsent]=useState(false);
  useEffect(()=>{
    const sync=()=>setMapConsent(hasExternalMediaConsent());
    sync();
    window.addEventListener(CONSENT_EVENT,sync);
    window.addEventListener("storage",sync);
    return()=>{window.removeEventListener(CONSENT_EVENT,sync);window.removeEventListener("storage",sync)};
  },[]);
  const [posterUnavailable,setPosterUnavailable]=useState(false);
  useEffect(()=>setPosterUnavailable(false),[event?.image_url]);

  useEffect(() => {
    if (!params?.id || (!preview && initialEvent?.id === Number(params.id))) return;
    let active = true;
    setError(null);
    const token=getWebToken();
    const result=preview ? (token ? getManageEvent(Number(params.id),token) : Promise.reject(new Error("Login required"))) : getEvent(params.id,undefined,inviteToken);
    result.then(data => { if (active) setEvent(data); }).catch(e => {
      if (active) setError(e instanceof Error ? e.message : "error");
    });
    return () => { active = false; };
  }, [params?.id,preview,inviteToken,initialEvent]);

  useEffect(()=>{getBookingConfig().then(cfg=>setDemoPayments(cfg.demo_payment_mode)).catch(()=>{});},[]);

  const [ticketLookup,setTicketLookup]=useState<EventTicketLookup|null>(null);
  const [ticketLookupRetry,setTicketLookupRetry]=useState(0);
  useEffect(()=>{
    const eventId=Number(params?.id);
    if(preview||!Number.isSafeInteger(eventId)||eventId<=0)return;
    let live=true;
    setTicketLookup({eventId,status:"loading",owned:null});
    void (async()=>{
      try{
        const guest=await restoreGuest();
        if(!live)return;
        if(!guest){setTicketLookup({eventId,status:"ready",owned:null});return;}
        const [tickets,telegram]=await Promise.all([getDemoTickets(guest.access_token),getVerifiedTelegramSession()]);
        const ticket=tickets.find(item=>item.event_id===eventId && item.ticket_status==="active");
        const registration=telegram?.bot_registrations.find(item=>item.id===eventId);
        const owned=ticket?{ticketId:ticket.id,pending:ticket.payment_status==="pending"}
          :registration?{ticketId:null,pending:registration.payment_status==="pending"}:null;
        if(live)setTicketLookup({eventId,status:"ready",owned});
      }catch{
        // An unavailable ticket API cannot be treated as proof that the user
        // has no reservation. Never briefly expose checkout in this state.
        if(live)setTicketLookup({eventId,status:"error",owned:null});
      }
    })();
    return ()=>{live=false};
  },[params?.id,preview,ticketLookupRetry]);

  if (error) {
    return <><AppHeader /><main className="page"><div className="state-card state-error">{userFacingError(error,language)}</div></main></>;
  }

  if (!event) {
    return <><AppHeader /><main className="page"><div className="state-card">{t(language, "loading")}</div></main></>;
  }

  const mapUrl=mapQuery(event);
  const eventUrl=typeof window!=="undefined" ? window.location.origin+`/events/${event.id}${inviteQuery?`?${inviteQuery}`:""}` : `/events/${event.id}`;

  const shareUrl=`https://tickettreat.eu/events/${event.id}${inviteQuery?`?${inviteQuery}`:""}`;
  const shareTitle=title;
  const shareWords={
    ru:{button:"Поделиться",whatsapp:"WhatsApp",copied:"Ссылка на мероприятие скопирована.",unavailable:"Не удалось скопировать ссылку. Используй WhatsApp или скопируй адрес вручную."},
    uk:{button:"Поділитися",whatsapp:"WhatsApp",copied:"Посилання на подію скопійовано.",unavailable:"Не вдалося скопіювати посилання. Скористайся WhatsApp або скопіюй адресу вручну."},
    cs:{button:"Sdílet akci",whatsapp:"WhatsApp",copied:"Odkaz na akci byl zkopírován.",unavailable:"Odkaz se nepodařilo zkopírovat. Použijte WhatsApp nebo adresu zkopírujte ručně."},
    en:{button:"Share event",whatsapp:"WhatsApp",copied:"Event link copied.",unavailable:"Could not copy the link. Use WhatsApp or copy the address manually."},
  }[language];
  async function shareEvent(){
    setShareNotice("");
    try {
      if(typeof navigator.share==="function"){
        await navigator.share({title:shareTitle,url:shareUrl});
        return;
      }
      await navigator.clipboard.writeText(shareUrl);
      setShareNotice(shareWords.copied);
    }catch(error){
      if(error instanceof Error && error.name==="AbortError")return;
      setShareNotice(shareWords.unavailable);
    }
  }

  const addInviteToMedia=(url:string)=>event.visibility==="link_only"&&inviteQuery&&url.startsWith("/api/gateway/demo/events/")
    ?url+(url.includes("?")?"&":"?")+inviteQuery:url;
  const posterUrl=preview&&!event.publication?.visible&&event.image_url?.includes(`/demo/events/${event.id}/poster`)
    ? `/api/gateway/demo/events/${event.id}/poster` : event.image_url?addInviteToMedia(event.image_url):null;
  const galleryUrls=preview&&!event.publication?.visible
    ? (event.gallery_urls||[]).map(url=>url.includes(`/demo/events/${event.id}/gallery/`)?
        `/api/gateway/demo/events/${event.id}/gallery/${url.split("/").pop()}`:url)
    : (event.gallery_urls||[]).map(addInviteToMedia);

  const langs = event.languages?.length
    ? event.languages.map((code) => LANGUAGE_NAMES[language][code]).join(", ")
    : t(language, "notSpecified");

  const when=dateParts(event.starts_at,language);
  const organizerName=event.organizer_profile?.display_name||(event.organizer==="Crowdly"?"TicketTreat":event.organizer)||"";
  const spotsText=event.spots_left==null?"":event.spots_left===0?t(language,"soldOut"):`${event.spots_left} ${({en:"spots left",cs:"volných míst",ru:"мест",uk:"місць"})[language]}`;
  const eventLookup=ticketLookup?.eventId===event.id?ticketLookup:null;
  const ticketLookupReady=eventLookup?.status==="ready";
  const ticketLookupError=eventLookup?.status==="error";
  const owned=ticketLookupReady?eventLookup.owned:null;
  const bookable=!preview&&!event.is_cancelled&&ticketLookupReady&&!owned&&event.spots_left!==0;
  const bookHref=`/checkout/${event.id}${inviteQuery||attributed?`?${[inviteQuery,attributed.replace(/^&/,"")].filter(Boolean).join("&")}`:""}`;
  const ticketWords={
    en:{checking:"Checking your registration…",failed:"Could not check your registration.",retry:"Try again",registered:"You're registered",pending:"Awaiting organizer confirmation",open:"Open my ticket"},
    cs:{checking:"Ověřujeme registraci…",failed:"Registraci se nepodařilo ověřit.",retry:"Zkusit znovu",registered:"Jste přihlášeni",pending:"Čeká na potvrzení pořadatele",open:"Otevřít vstupenku"},
    ru:{checking:"Проверяем регистрацию…",failed:"Не удалось проверить регистрацию.",retry:"Повторить",registered:"Вы записаны",pending:"Ожидаем подтверждения организатора",open:"Открыть мой билет"},
    uk:{checking:"Перевіряємо реєстрацію…",failed:"Не вдалося перевірити реєстрацію.",retry:"Повторити",registered:"Ви зареєстровані",pending:"Очікуємо підтвердження організатора",open:"Відкрити мій квиток"}
  }[language];
  const ticketHref=owned?.ticketId&&!owned.pending?`/tickets/${owned.ticketId}?show=qr`:"/tickets";
  const ticketLabel=owned?.ticketId&&!owned.pending?ticketWords.open:t(language,"tickets");
  const showBookingBar=!preview&&!event.is_cancelled&&(!ticketLookupReady||!!owned||bookable);
  const bookingBarLabel=!ticketLookupReady?(ticketLookupError?ticketWords.failed:ticketWords.checking)
    :owned?ticketLabel:t(language,"join");

  return (
    <div className="app-shell">
      <AppHeader />
      <main className="page event-page ev2">
        <Link href={preview?`/admin/events/${event.id}`:"/"} className="back-link">{preview?previewWords.manage:t(language, "back")}</Link>
        {!preview&&event.visibility==="link_only"&&<div className="state-card" role="status">{language==="ru"?"Закрытое мероприятие. Доступ только по ссылке-приглашению.":language==="cs"?"Soukromá událost. Přístup pouze přes pozvánku.":language==="uk"?"Закрита подія. Доступ лише за запрошенням.":"Invitation-only event. Share this private link only with invited guests."}</div>}
        {preview&&<div className="state-card" role="status"><strong>{previewWords.title}</strong> {event.publication?.visible?previewWords.published:previewWords.draft}</div>}

        <section className="event-hero">
          <div className="ev2-media">
          {posterUrl && !posterUnavailable ? (
            // eslint-disable-next-line @next/next/no-img-element
            <PosterViewer src={posterUrl}><img className="event-image" src={posterUrl} alt="" onError={()=>setPosterUnavailable(true)} /></PosterViewer>
          ) : (
            <PosterArt seed={event.id} className="event-image tp-event-art" label={title}/>
          )}
          </div>

          <div className="event-hero-copy">
            {when&&<p className="ev2-date"><b>{when.day}</b><span><strong>{when.month}</strong><small>{when.weekday}, {when.time}</small></span></p>}
            <div className="event-badges">
              {event.is_cancelled && <span className="status status-danger">{t(language, "cancelled")}</span>}
              {event.spots_left === 0 && <span className="status status-danger">{t(language, "soldOut")}</span>}
              {demoPayments&&<span className="status status-demo">{t(language, "demo")}</span>}
            </div>
            <h1>{title}</h1>
            <p className="ev2-where">{[event.location,organizerName].filter(Boolean).join(", ")}</p>
            {eventTags(event).length>0&&<ul className="tp-ecard-tags is-hero">{eventTags(event).map(tag=><li key={tag}>{categoryFor(tag,categories)?categoryLabel(categoryFor(tag,categories)!,language):tag}</li>)}</ul>}
          </div>
        </section>

        {preview ? <section className="state-card"><h2>{previewWords.card}</h2><p>{previewWords.cardInfo}</p></section> : event.is_cancelled ? (
          <section className="state-card state-error">
            <h2>{t(language,"cancelled")}</h2>
            <p><strong>{language==="en"?"Cancellation reason":language==="cs"?"Důvod zrušení":language==="uk"?"Причина скасування":"Причина отмены"}:</strong> {event.cancellation_reason || "-"}</p>
            <p>{language==="en"?"Registration is closed.":language==="cs"?"Registrace je uzavřena.":language==="uk"?"Реєстрацію закрито.":"Регистрация закрыта."}</p>
          </section>
        ) : !ticketLookupReady ? (
          <section className="join-card ev2-book" role="status">
            <p>{ticketLookupError?ticketWords.failed:ticketWords.checking}</p>
            {ticketLookupError&&<button className="button button-outline" type="button" onClick={()=>setTicketLookupRetry(retry=>retry+1)}>{ticketWords.retry}</button>}
          </section>
        ) : owned ? (
          <div className="panel">
            {owned.pending && <p role="status">{ticketWords.pending}</p>}
            <Link className="button button-primary" href={ticketHref}>
              {ticketLabel}
            </Link>
          </div>
        ) : (
          <section className="join-card ev2-book">
            <div className="ev2-book-price"><strong>{formatPrice(event, language)}</strong>{spotsText&&<span>{spotsText}</span>}</div>
            {event.spots_left === 0 ? (
              <Link className="button button-sun" href={`/checkout/${event.id}?waitlist=1${attributed}${inviteQuery?`&${inviteQuery}`:""}`}>{t(language, "waitlist")}</Link>
            ) : (
              <Link className="button button-primary tt-island" href={`/checkout/${event.id}${inviteQuery||attributed?`?${[inviteQuery,attributed.replace(/^&/,"")].filter(Boolean).join("&")}`:""}`}>{t(language, "join")}<span className="tt-island-dot" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4V7Z"/><path d="M14 6v1.5M14 11.2v1.6M14 16.5V18"/></svg></span></Link>
            )}
            <p className="ev2-book-note">{Number(event.price||0)<=0
                ? (language==="ru"?"Бесплатный QR-билет после подтверждённой регистрации.":language==="cs"?"QR vstupenka zdarma po ověřené registraci.":language==="uk"?"Безкоштовний QR-квиток після підтвердженої реєстрації.":"Free QR ticket after verified registration.")
                : (language==="ru"?"Запись и QR-билет оформляются сразу, без подтверждения оплаты. TicketTreat не принимает и не проверяет платежи. Условия оплаты уточняй у организатора.":language==="cs"?"Registrace a QR vstupenka se vydají okamžitě bez potvrzení platby. TicketTreat platby nevybírá ani neověřuje. Podmínky si ověřte u pořadatele.":language==="uk"?"Запис і QR-квиток оформлюються одразу без підтвердження оплати. TicketTreat не приймає та не перевіряє платежі. Умови уточнюй в організатора.":"Registration and QR tickets are immediate, without payment confirmation. TicketTreat does not collect or verify payment; check arrangements with the organizer.")}</p>
          </section>
        )}
        <section className="detail-grid">
          <div className="detail-item"><span>{t(language, "startsAt")}</span><strong>{formatDate(event.starts_at, language)}</strong></div>
          <div className="detail-item"><span>{t(language, "location")}</span><strong>{event.location || "-"}</strong></div>
          <div className="detail-item"><span>{(event.organizer_profiles?.length||0)>1?(language==="cs"?"Pořadatelé":"Organizers"):t(language,"organizer")}</span>
            <strong className="tt-event-organizer-list">{(event.organizer_profiles?.length?event.organizer_profiles:(event.organizer_profile?[event.organizer_profile]:[])).length ?
              (event.organizer_profiles?.length?event.organizer_profiles:[event.organizer_profile!]).map((profile,index)=><span key={profile.slug}>
                {index>0&&<span className="tt-organizer-separator"> · </span>}<Link href={`/organizers/${profile.slug}`} className="tt-organizer-link">{profile.display_name}</Link>
              </span>) : (event.organizer === "Crowdly" ? "TicketTreat" : (event.organizer || "TicketTreat"))}</strong>
          </div>
          <div className="detail-item"><span>{t(language, "languages")}</span><strong>{langs}</strong></div>
        </section>
        {!event.is_cancelled&&!preview&&event.organizer&&event.organizer!=="Crowdly"&&<RewardsPlate organizer={event.organizer} slug={event.organizer_profile?.slug} title={event.organizer_profile?.display_name} language={language}/>}
        {event.description && <section className="ev2-about"><h2>{({en:"About the event",cs:"O akci",ru:"Об ивенте",uk:"Про подію"})[language]}</h2><p className="event-description">{description}</p></section>}
        {(galleryUrls.length>0 || event.video_url) && <details open className="panel"><summary>{({en:"Photos and video",cs:"Fotografie a video",ru:"Фото и видео",uk:"Фото та відео"})[language]}</summary>
          {galleryUrls.length>0&&<PhotoViewer sources={galleryUrls}>{thumbnail=>
            <div className="event-media-gallery">{galleryUrls.map((url,index)=>
              <div key={url+index}>{thumbnail(index,<img src={url} alt="" loading="lazy" referrerPolicy="no-referrer"/>)}</div>
            )}</div>
          }</PhotoViewer>}
        {event.video_url && <>
          <a className="button button-outline" href={event.video_url} target="_blank" rel="noopener noreferrer">
          {language==="ru"?"Смотреть видео":language==="uk"?"Дивитися відео":language==="cs"?"Zobrazit video":"Watch video"}</a>
        </>}
        </details>}
        {!preview&&<EventOrganizerChat eventId={event.id} inviteToken={inviteToken}/>}
        <section className="panel" style={{marginTop:20,marginBottom:20}}>
          <h2>{language==="ru"?"Как добраться и сохранить дату":language==="cs"?"Místo a kalendář":language==="uk"?"Як дістатися та календар":"Venue and calendar"}</h2>
          <div className="tt-event-share-actions">
            {event.starts_at&&<button type="button" className="button button-outline" onClick={()=>downloadCalendar({...event,title,description},eventUrl)}>{language==="ru"?"Добавить в календарь":language==="cs"?"Přidat do kalendáře":language==="uk"?"Додати в календар":"Add to calendar"}</button>}
            {!preview&&<>
              <button type="button" className="button button-outline" onClick={shareEvent}>{shareWords.button}</button>
              <a className="button button-outline" href={`https://wa.me/?text=${encodeURIComponent(title+" "+shareUrl)}`} target="_blank" rel="noopener noreferrer" aria-label={`${shareWords.button}: ${shareWords.whatsapp}`}>{shareWords.whatsapp}</a>
            </>}
            {event.venue_url&&<a className="button button-outline" href={event.venue_url} target="_blank" rel="noopener noreferrer">{language==="ru"?"Сайт площадки":language==="cs"?"Web místa konání":language==="uk"?"Сайт майданчика":"Venue website"}</a>}
            {mapUrl&&<><a className="button button-outline" href={mapUrl} target="_blank" rel="noopener noreferrer">{language==="ru"?"Открыть карту":language==="cs"?"Otevřít mapu":language==="uk"?"Відкрити карту":"Open map"}</a>
              <button type="button" className="button button-outline" onClick={()=>setMapOpen(v=>!v)}>{mapOpen?previewWords.hideMap:previewWords.showMap}</button></>}
          </div>
          {shareNotice&&<p role="status" className="form-note">{shareNotice}</p>}
          {mapOpen&&mapUrl&&(mapConsent ? <iframe title={previewWords.mapTitle} loading="lazy" referrerPolicy="no-referrer"
            style={{width:"100%",height:300,border:0,borderRadius:12,marginTop:16}}
            src={`https://maps.google.com/maps?q=${encodeURIComponent([event.location,event.city,event.country_code].filter(Boolean).join(", "))}&output=embed`} /> : <div className="state-card tt-map-consent-placeholder" role="status">
            <p>{language==="ru"?"Для встроенной карты требуется разрешение на сторонний контент Google Maps. Можно использовать ссылку «Открыть карту» без загрузки карты на этом сайте.":language==="cs"?"Pro vloženou mapu je potřeba souhlas s externím obsahem Google Maps. Můžete otevřít mapu samostatným odkazem.":language==="uk"?"Для вбудованої карти потрібен дозвіл на сторонній вміст Google Maps. Ви можете відкрити карту окремим посиланням.":"The embedded Google Maps frame requires optional consent. Alternatively, use the external Open map link."}</p>
            <button className="button button-outline" type="button" onClick={openCookieSettings}>{language==="ru"?"Настроить cookies":language==="cs"?"Nastavení cookies":language==="uk"?"Налаштувати cookies":"Manage cookie preferences"}</button>
          </div>)}
        </section>

<PageFaq topic="event"/>
        {showBookingBar&&<EventBookingBar label={bookingBarLabel}>
          {!ticketLookupReady? <>
            <span role="status"><strong>{ticketLookupError?ticketWords.failed:ticketWords.checking}</strong></span>
            {ticketLookupError?<button className="button button-outline" type="button" onClick={()=>setTicketLookupRetry(retry=>retry+1)}>{ticketWords.retry}</button>
              :<span className="button button-outline" aria-disabled="true">{t(language,"loading")}</span>}
          </>:owned? <>
            <span><strong>{ticketWords.registered}</strong>{owned.pending&&<small>{ticketWords.pending}</small>}</span>
            <Link className="button button-primary" href={ticketHref}>{ticketLabel}</Link>
          </>: <>
            <span><strong>{formatPrice(event, language)}</strong>{spotsText&&<small>{spotsText}</small>}</span>
            <Link className="button button-primary tt-island" href={bookHref}>{t(language, "join")}<span className="tt-island-dot" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4V7Z"/><path d="M14 6v1.5M14 11.2v1.6M14 16.5V18"/></svg></span></Link>
          </>}
        </EventBookingBar>}
      </main>
    </div>
  );
}
