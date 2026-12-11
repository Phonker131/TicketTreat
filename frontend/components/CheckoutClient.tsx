"use client";
import {EventTitle} from "@/lib/use-event-translation";

import {rememberBooking} from "@/lib/booking-return";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import Script from "next/script";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { useLanguage } from "@/components/LanguageProvider";
import { createDemoGuest, demoCheckout, getEvent, joinWaitlist, getBookingConfig, getWaitlistOfferStatus,claimWaitlistOffer,declineWaitlistOffer,requestQuickSignup,confirmQuickSignup, createStripeCheckout, getStripeCheckoutStatus } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { t } from "@/lib/i18n";
import {userFacingError} from "@/lib/user-facing-errors";
import { getStoredGuestToken, restoreGuest, storeGuest,setWebAuth } from "@/lib/session";
import type { TicketTreatEvent, DemoGuest, } from "@/lib/types";

import type {StripeCheckoutStatus} from "@/lib/api";

type StripeEmbedded = {mount:(element:HTMLElement)=>void;destroy:()=>void};
type StripeBrowser = (key:string,options:{stripeAccount:string})=>{
  createEmbeddedCheckoutPage:(options:{fetchClientSecret:()=>Promise<string>;onComplete:()=>void})=>Promise<StripeEmbedded>;
};
declare global { interface Window {Stripe?:StripeBrowser} }

const CHECKOUT_TEXT={"en":{"reserved":"A place has been reserved for you. Confirm it before the deadline.","codeSent":"If eligible, a sign-up code has been sent.","confirmed":"Email verified. You can now get your free ticket.","declined":"Offer declined.","declineConfirm":"Decline the available place?","quickIntro":"No password needed: enter your name and email, then confirm a one-time code.","accept":"I have reviewed the ","and":"and ","getCode":"Send sign-up code","oneTime":"One-time 8-digit code","verify":"Verify and continue","paymentUnavailable":"Paid ticket sales are not available yet. Please check back later.","quickTitle":"Quick signup","alreadyBot":"You are already registered. See your registration in My tickets."},"cs":{"reserved":"Místo je pro vás rezervováno. Potvrďte ho před uplynutím lhůty.","codeSent":"Pokud je účet způsobilý, byl odeslán registrační kód.","confirmed":"E-mail byl ověřen. Nyní můžete získat vstupenku zdarma.","declined":"Nabídka byla odmítnuta.","declineConfirm":"Odmítnout nabídnuté místo?","quickIntro":"Bez hesla: vyplňte jméno a e-mail a potvrďte jednorázový kód.","accept":"Seznámil/a jsem se s ","and":"a ","getCode":"Odeslat registrační kód","oneTime":"Jednorázový osmimístný kód","verify":"Ověřit e-mail a pokračovat","paymentUnavailable":"Prodej placených vstupenek zatím není dostupný. Zkuste to později.","quickTitle":"Rychlá registrace","alreadyBot":"Už jste zaregistrováni. Registraci najdete v sekci Moje vstupenky."},"ru":{"reserved":"Место зарезервировано для тебя. Подтверди его до указанного срока.","codeSent":"Если аккаунт подходит для регистрации, код отправлен.","confirmed":"Email подтверждён. Теперь можно получить бесплатный билет.","declined":"Предложение отклонено.","declineConfirm":"Отказаться от предложенного места?","quickIntro":"Без пароля: укажи имя, email и подтверди одноразовый код. Билет станет доступен после проверки почты.","accept":"Я ознакомился с ","and":"и ","getCode":"Получить код на email","oneTime":"Одноразовый код (8 цифр)","verify":"Подтвердить email","paymentUnavailable":"Продажа платных билетов пока недоступна. Попробуй позже.","quickTitle":"Быстрая регистрация","alreadyBot":"Ты уже записан на этот ивент. Запись видна в разделе «Мои билеты»."},"uk":{"reserved":"Місце зарезервовано для тебе. Підтвердь його до кінця терміну.","codeSent":"Якщо акаунт підходить для реєстрації, код надіслано.","confirmed":"Email підтверджено. Тепер можна отримати безкоштовний квиток.","declined":"Пропозицію відхилено.","declineConfirm":"Відмовитися від запропонованого місця?","quickIntro":"Без пароля: введи ім’я, email і підтвердь одноразовий код. Квиток стане доступним після перевірки пошти.","accept":"Я ознайомився з ","and":"та ","getCode":"Отримати код на email","oneTime":"Одноразовий код (8 цифр)","verify":"Підтвердити email","paymentUnavailable":"Продаж платних квитків поки недоступний. Спробуй пізніше.","quickTitle":"Швидка реєстрація","alreadyBot":"Ти вже зареєстрований. Запис доступний у розділі «Мої квитки»."}};

export function CheckoutClient() {
  const params = useParams<{id: string}>();
  const router = useRouter();
  const search = useSearchParams();
  const { language } = useLanguage();
  const txt={
    ...CHECKOUT_TEXT[language],
    alreadyBot:{
      en:"You are already registered for this event. Find your registration in My tickets.",
      cs:"Na tuto akci už jste zaregistrováni. Registraci najdete v sekci Moje vstupenky.",
      ru:"Ты уже записан на это событие. Запись видна в разделе «Мои билеты».",
      uk:"Ти вже зареєстрований на цю подію. Запис доступний у розділі «Мої квитки»."
    }[language]
  };
  const show=(value:string)=>value.startsWith("msg:")?txt[value.slice(4) as keyof typeof txt]||value:value;

  const eventId = Number(params?.id);
  const wantsWaitlist = search.get("waitlist") === "1";
  const candidate=search.get("invite");
  const invite=candidate&&/^[A-Za-z0-9_-]{43}$/.test(candidate)?candidate:null;
  const rawSource=(search.get("utm_source")||search.get("ref")||"direct").toLowerCase();
  const attributionSource=/^[a-z0-9_-]{1,40}$/.test(rawSource)?rawSource:"direct";

  const [event, setEvent] = useState<TicketTreatEvent | null>(null);
  const [guest, setGuest] = useState<DemoGuest | null>(null);
  const [loadingGuest, setLoadingGuest] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [offer,setOffer]=useState<{status:string;expires_at:string|null;position:number|null}|null>(null);
  const [bookingConfig,setBookingConfig] = useState<{demo_payment_mode:boolean;verified_accounts_required:boolean}|null>(null);

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [quickCode,setQuickCode]=useState("");
  const [quickSent,setQuickSent]=useState(false);
  const [privacyAccepted,setPrivacyAccepted]=useState(false);

  useEffect(() => {
    if (!Number.isFinite(eventId)) return;
    getEvent(eventId,undefined,invite).then(setEvent).catch(err => setMessage(userFacingError(err,language)));
  }, [eventId, language, invite]);

  useEffect(()=>{getBookingConfig().then(setBookingConfig).catch(()=>setBookingConfig({demo_payment_mode:false,verified_accounts_required:true}));},[]);

  useEffect(() => {
    restoreGuest()
      .then(setGuest)
      .catch(err => setMessage(userFacingError(err,language)))
      .finally(() => setLoadingGuest(false));
  }, []);

  useEffect(()=>{
    if(!guest||!eventId)return;
    let active=true;
    void getWaitlistOfferStatus(eventId).then(value=>{if(active)setOffer(value)}).catch(()=>{});
    return()=>{active=false};
  },[guest,eventId]);
  const price = useMemo(() => event ? formatPrice(event, language) : "", [event, language]);
  const isFree = Boolean(event && Number(event.price || 0) <= 0);
  const freeLabel = language === "ru" ? "Бесплатно" : language === "uk" ? "Безкоштовно" :
    language === "cs" ? "Zdarma" : "Free";
  const registerLabel = isFree
    ? (language === "ru" ? "Получить бесплатный билет" : language === "uk" ? "Отримати безкоштовний квиток" : language === "cs" ? "Získat vstupenku zdarma" : "Get free ticket")
    : (language === "ru" ? "Записаться и получить билет" : language === "uk" ? "Записатись і отримати квиток" : language === "cs" ? "Registrovat se a získat vstupenku" : "Register and get ticket");
  const paidNotice = language === "ru" ? "Запись подтверждается сразу и выдаётся QR-билет. TicketTreat не принимает и не проверяет оплату: о способе оплаты договаривайся с организатором отдельно." :
    language === "uk" ? "Запис підтверджується відразу, QR-квиток видається одразу. TicketTreat не приймає й не перевіряє оплату: домовляйся з організатором окремо." :
    language === "cs" ? "Registrace a QR vstupenka se vydají okamžitě. TicketTreat platby nevybírá ani neověřuje; platební podmínky řešte samostatně s pořadatelem." :
    "Registration immediately issues a QR ticket. TicketTreat does not collect or verify payment; arrange payment terms separately with the organizer.";

  async function submitGuest(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const created = await createDemoGuest({
        first_name: firstName,
        last_name: lastName || null,
        email,
      });
      storeGuest(created);
      setGuest(created);
    } catch (err) {
      setMessage(userFacingError(err,language));
    } finally {
      setBusy(false);
    }
  }

  async function performCheckout() {
    if (!event || !guest) return;
    setBusy(true);
    setMessage(null);
    try {
      if(offer?.status==="offered"){
        const result=await claimWaitlistOffer(event.id,language,invite);
        router.push(`/tickets/${result.ticket.id}?registered=1`);
        return;
      }
      if (wantsWaitlist || event.spots_left === 0) {
        const result = await joinWaitlist(event.id, guest.access_token,invite);
        if(result.status==="offered"){
          const next=await getWaitlistOfferStatus(event.id);setOffer(next);
          setMessage("msg:reserved");
        }else{
          setOffer({status:"waiting",expires_at:null,position:result.position ?? null});
          setMessage(null);
        }
        return;
      }

      const result = await demoCheckout(event.id, guest.access_token, language, attributionSource,invite);
      router.push(`/tickets/${result.ticket.id}?registered=1`);
    } catch (err) {
      const text = err instanceof Error ? err.message : "Error";
      if (text === "event_full") {
        setMessage(t(language, "soldOut"));
      } else if (text === "already_registered_via_bot") {
        setMessage("msg:alreadyBot");
      } else {
        setMessage(userFacingError(err,language));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app-shell">
      <AppHeader />
      <main className="page narrow-page">
        <div className="checkout-header">
          {bookingConfig?.demo_payment_mode && !event?.stripe_checkout_required && <span className="status status-demo">{t(language, "demo")}</span>}
          <h1>{t(language, "checkout")}</h1>
          {bookingConfig?.demo_payment_mode && !event?.stripe_checkout_required && <p>{t(language, "demoHint")}</p>}
        </div>

        {!event || loadingGuest ? (
          <div className="state-card">{t(language, "loading")}</div>
        ) : (
          <>
            <section className="checkout-summary">
              <div>
                <small>{event.organizer || "TicketTreat"}</small>
                <h2><EventTitle event={event}/></h2>
                {event.starts_at&&<p className="tt-checkout-when">{formatDate(event.starts_at, language)}</p>}
              </div>
              <strong>{isFree ? freeLabel : price}</strong>
            </section>

            {!isFree&&event.stripe_checkout_required!==true&&<p className="state-card" role="status">{paidNotice}</p>}
            {event.stripe_checkout_required===true ? <PaidCheckout event={event} guest={guest} language={language} source={attributionSource} invite={invite}/> : !guest ? (
              <>
              <div className="panel form-stack">
                <h2>{({en:"Sign in to book", cs:"Přihlášení k rezervaci", ru:"Войди для записи", uk:"Увійди для реєстрації"})[language]}</h2>
                <Link href="/login" onClick={rememberBooking} className="button button-primary">
                  {({en:"Sign in",cs:"Přihlásit se",ru:"Войти",uk:"Увійти"})[language]}
                </Link>
              {bookingConfig?.verified_accounts_required&&<details className="form-stack"><summary>{({en:"Continue by email",cs:"Pokračovat e-mailem",ru:"Продолжить по email",uk:"Продовжити через email"})[language]}</summary>
                {!quickSent && <form className="form-stack" onSubmit={async e=>{
                  e.preventDefault();
                  setBusy(true);
                  setMessage(null);
                  try {
                    await requestQuickSignup(email, firstName, privacyAccepted);
                    setQuickSent(true);
                    setMessage("msg:codeSent");
                  } catch (err) {
                    setMessage(userFacingError(err,language));
                  } finally {
                    setBusy(false);
                  }
                }}>
                  <p className="form-note">{txt.quickIntro}</p>
                  <label>{t(language,"firstName")}<input required value={firstName} maxLength={100}
                    autoComplete="given-name" onChange={e=>setFirstName(e.target.value)}/></label>
                  <label>Email<input type="email" required value={email} autoComplete="email"
                    onChange={e=>setEmail(e.target.value)}/></label>
                  <label style={{display:"flex",alignItems:"start",gap:10}}>
                    <input type="checkbox" checked={privacyAccepted} onChange={e=>setPrivacyAccepted(e.target.checked)}/>
                    <span>{txt.accept}
                      <Link href="/terms">{language==="ru"?"условиями использования":language==="cs"?"obchodními podmínkami":language==="uk"?"умовами користування":"Terms of Service"}</Link>
                      {" "}{txt.and}
                      <Link href="/privacy-policy">{language==="ru"?"политикой конфиденциальности":language==="cs"?"zásadami ochrany osobních údajů":language==="uk"?"політикою конфіденційності":"Privacy Policy"}</Link>.
                    </span>
                  </label>
                  <button className="button button-primary" disabled={busy || !firstName.trim() || !privacyAccepted}>
                    {txt.getCode}
                  </button>
                </form>}
                {quickSent&&<form className="form-stack" onSubmit={async(e)=>{e.preventDefault();setBusy(true);setMessage(null);
                  try{const auth=await confirmQuickSignup(email,quickCode);setWebAuth(auth);
                    setGuest(auth.profile.guest);setQuickCode("");setQuickSent(false);
                    setMessage("msg:confirmed");
                  }catch(err){setMessage(userFacingError(err,language));}finally{setBusy(false);}}}>
                  <p className="form-note">{email}</p>
                  <label>{txt.oneTime}
                    <input autoFocus type="text" name="one-time-code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{8}" maxLength={8}
                      required value={quickCode} onChange={e=>setQuickCode(e.target.value)}/>
                  </label>
                  <button className="button button-primary" disabled={busy||quickCode.length!==8}>
                    {txt.verify}
                  </button>
                  <button type="button" className="button button-outline" disabled={busy} onClick={()=>{
                    setQuickSent(false);
                    setQuickCode("");
                    setMessage(null);
                  }}>
                    {({en:"Edit email or request a new code",cs:"Upravit e-mail nebo požádat o nový kód",ru:"Изменить почту или запросить новый код",uk:"Змінити пошту або запросити новий код"})[language]}
                  </button>
                </form>}
              </details>}
              </div>
              {bookingConfig && !bookingConfig?.verified_accounts_required && <form className="panel form-stack" onSubmit={submitGuest}>
                <h2>{t(language, "yourDetails")}</h2>
                <label>{t(language, "firstName")}<input required value={firstName} onChange={(e) => setFirstName(e.target.value)} /></label>
                <label>{t(language, "lastName")}<input value={lastName} onChange={(e) => setLastName(e.target.value)} /></label>
                <label>{t(language, "email")}<input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
                              <p className="tt-legal-at-collection">
                {language==="ru"?"Регистрация и обработка данных выполняются по ":language==="uk"?"Реєстрація та обробка даних здійснюються відповідно до ":language==="cs"?"Informace o registraci a zpracování osobních údajů: ":"Registration and data handling: "}
                <Link href="/terms" target="_blank" rel="noopener noreferrer">{language==="ru"?"условиям использования":language==="uk"?"умов користування":language==="cs"?"Obchodní podmínky":"Terms of Service"}</Link>
                {", "}
                <Link href="/privacy-policy" target="_blank" rel="noopener noreferrer">{language==="ru"?"политика конфиденциальности":language==="uk"?"політика конфіденційності":language==="cs"?"Ochrana osobních údajů":"Privacy Policy"}</Link>.
              </p>
                <button className="button button-primary" disabled={busy}>{busy ? t(language, "loading") : t(language, "continue")}</button>
              </form>}
              </>
            ) : (
              <section className="panel">
                <div className="guest-chip">
                  <div className="avatar">{guest.first_name.charAt(0).toUpperCase()}</div>
                  <div><strong>{guest.first_name} {guest.last_name || ""}</strong><small>{guest.email || (language==="cs"?"Účet TicketTreat":"TicketTreat account")}</small></div>
                </div>

                {offer?.status==="offered" ? (
                  <section className="form-stack" aria-live="polite">
                    <h2>{language==="ru"?"Ваше место освободилось":language==="cs"?"Místo je pro vás připraveno":language==="uk"?"Місце для вас доступне":"Your seat is available"}</h2>
                    <p>{language==="ru"?"Место временно зарезервировано до:":language==="cs"?"Rezervace platí do:":language==="uk"?"Резервація діє до:":"Reserved until:"}{" "}
                      <strong>{offer.expires_at?new Date(offer.expires_at).toLocaleString():"-"}</strong></p>
                    <button className="button button-primary button-wide" disabled={busy}
                      onClick={performCheckout}>{busy?t(language,"loading"):registerLabel}</button>
                    <button className="button button-outline" disabled={busy} onClick={async()=>{
                      if(!window.confirm(txt.declineConfirm))return;
                      setBusy(true);
                      try{await declineWaitlistOffer(event.id);setOffer({status:"declined",expires_at:null,position:null});
                        setMessage("msg:declined");}
                      catch(err){setMessage(userFacingError(err,language));}
                      finally{setBusy(false);}
                    }}>{language==="ru"?"Отказаться от места":language==="cs"?"Odmítnout místo":language==="uk"?"Відмовитись від місця":"Decline offer"}</button>
                  </section>
                ) : offer?.status==="waiting" ? (
                  <p role="status">{t(language,"waitlistJoined")}{offer.position ? ` #${offer.position}` : ""}</p>
                ) : wantsWaitlist || event.spots_left === 0 ? (
                  <>
                    <h2>{t(language, "waitlist")}</h2>
                    <p>{t(language, "soldOut")}</p>
                    <button className="button button-sun button-wide" onClick={performCheckout} disabled={busy}>
                      {busy ? t(language, "loading") : t(language, "waitlist")}
                    </button>
                  </>
                ) : (
                  <>
                    <h2>{isFree?freeLabel:price}</h2>
                    <p className="demo-banner">{isFree?(
                      language === "ru" ? "Оплата не нужна. После регистрации сразу получишь QR-билет." :
                      language === "uk" ? "Оплата не потрібна. QR-квиток буде доступний одразу." :
                      language === "cs" ? "Platba není potřeba. QR vstupenka bude připravena ihned." :
                      "No payment required. Your QR ticket will be ready immediately."
                    ):paidNotice}</p>
              <p className="tt-legal-at-collection">
                {language==="ru"?"Регистрация и обработка данных выполняются по ":language==="uk"?"Реєстрація та обробка даних здійснюються відповідно до ":language==="cs"?"Informace o registraci a zpracování osobních údajů: ":"Registration and data handling: "}
                <Link href="/terms" target="_blank" rel="noopener noreferrer">{language==="ru"?"условиям использования":language==="uk"?"умов користування":language==="cs"?"Obchodní podmínky":"Terms of Service"}</Link>
                {", "}
                <Link href="/privacy-policy" target="_blank" rel="noopener noreferrer">{language==="ru"?"политика конфиденциальности":language==="uk"?"політика конфіденційності":language==="cs"?"Ochrana osobních údajů":"Privacy Policy"}</Link>.
              </p>
                    <button className="button button-primary button-wide" onClick={performCheckout} disabled={busy}>
                      {busy ? t(language, "loading") : registerLabel}
                    </button>
                  </>
                )}
              </section>
            )}
          </>
        )}

        {message && <div className="state-card">{show(message)}</div>}
      </main>
    </div>
  );
}

function PaidCheckout({event,guest,language,source,invite}:{
  event:TicketTreatEvent;guest:DemoGuest|null;
  language:"en"|"cs"|"ru"|"uk";source:string;invite:string|null;
}){
  const [state,setState]=useState<StripeCheckoutStatus|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [stripeReady,setStripeReady]=useState(false);
  const [confirmedQuote,setConfirmedQuote]=useState("");
  const offer=state?.purchase_offer;
  const offerLanguage=language==="cs"?"cs":"en";
  const offerAccepted=confirmedQuote===`${offer?.quote_sha256}:${offerLanguage}`;
  const [embedded,setEmbedded]=useState<{client_secret:string;publishable_key:string;connected_account:string}|null>(null);
  const checkoutRoot=useRef<HTMLDivElement|null>(null);
  const refresh=()=>getStripeCheckoutStatus(event.id,invite).then(setState).catch(e=>setError(userFacingError(e,language)));
  useEffect(()=>{
    if(!guest)return;
    void refresh();
    const poll=window.setInterval(()=>{
      if(document.visibilityState==="visible")void refresh();
    },15000);
    return()=>window.clearInterval(poll);
  },[event.id,guest?.id]);
  const label=(en:string,ru:string,cs:string,uk:string)=>language==="ru"?ru:language==="cs"?cs:language==="uk"?uk:en;
  const qaUnavailable=(code:string|null|undefined)=>{
    switch(code){
      case "stripe_provider_not_ready":return label(
        "Stripe has not confirmed this event organizer's card and payout capabilities. Do not repeat identity verification; the QA team is checking the Stripe connection.",
        "Stripe не подтвердил приём карт и выплаты для организатора этого события. Не проходи проверку личности повторно: мы проверяем подключение.",
        "Stripe nepotvrdil platby kartou a výplaty tohoto pořadatele. Neopakujte ověření totožnosti, kontrolujeme připojení.",
        "Stripe не підтвердив карткові платежі та виплати цього організатора. Не проходьте перевірку особи повторно, перевіряємо підключення.");
      case "seller_billing_identity_missing":return label(
        "The event organizer must first save their registered name and a valid IČO in TicketTreat's finance section.",
        "Организатор должен сохранить юридическое название и корректный IČO в финансовом разделе TicketTreat.",
        "Pořadatel musí nejdříve uložit právní název a platné IČO ve financích TicketTreat.",
        "Організатор має зберегти юридичну назву та коректний IČO у фінансовому розділі TicketTreat.");
      case "seller_stripe_not_connected":return label(
        "Stripe is not connected to this event organizer.","Stripe не подключён к организатору этого события.",
        "Stripe není připojen k tomuto pořadateli.","Stripe не підключено до цього організатора.");
      case "stripe_mode_disabled":return label(
        "Sandbox payments are disabled on the QA server.","Тестовые оплаты отключены на QA-сервере.",
        "Sandbox platby jsou na QA serveru vypnuté.","Тестові платежі вимкнені на QA сервері.");
      default:return label("Online payment is not enabled for this event.","Онлайн-оплата для этого события пока недоступна.",
        "Online platba pro tuto akci zatím není dostupná.","Онлайн-оплата для цієї події поки недоступна.");
    }
  };
  useEffect(()=>{
    if(!embedded||!stripeReady||!checkoutRoot.current||!window.Stripe)return;
    let cancelled=false;let instance:StripeEmbedded|null=null;
    try{
      const stripe=window.Stripe(embedded.publishable_key,{stripeAccount:embedded.connected_account});
      void stripe.createEmbeddedCheckoutPage({fetchClientSecret:async()=>embedded.client_secret,onComplete:()=>{
        setEmbedded(null);void refresh();
      }}).then(checkout=>{
        if(cancelled){checkout.destroy();return;}
        instance=checkout;
        if(checkoutRoot.current)checkout.mount(checkoutRoot.current);
      }).catch(()=>{if(!cancelled)setError(label("Payment form could not be loaded.","Не удалось загрузить форму оплаты.","Platební formulář se nepodařilo načíst.","Не вдалося завантажити оплату."));});
    }catch{setError(label("Payment form could not be loaded.","Не удалось загрузить форму оплаты.","Platební formulář se nepodařilo načíst.","Не вдалося завантажити оплату."));}
    return()=>{cancelled=true;instance?.destroy();};
  // A new session replaces the mounted form; never reuse it for another account.
  },[embedded,stripeReady]);
  async function startStripe(){
    setBusy(true);setError("");
    try{
      if(offer&&!offerAccepted)return;
      const result=await createStripeCheckout(event.id,language,source,invite,offer?.quote_sha256);
      if(!/^pk_(test|live)_[A-Za-z0-9]+$/.test(result.publishable_key)||
         !/^acct_[A-Za-z0-9]+$/.test(result.connected_account)||
         !result.client_secret.startsWith("cs_"))throw new Error("invalid_checkout_session");
      setEmbedded({client_secret:result.client_secret,
        publishable_key:result.publishable_key,connected_account:result.connected_account});
    }catch(e){setError(userFacingError(e,language));void refresh()}
    finally{setBusy(false)}
  }
  return <section className="panel form-stack">
    <Script src="https://js.stripe.com/endive/stripe.js" strategy="afterInteractive" onReady={()=>setStripeReady(true)}
      onError={()=>setError(label("Payment service is unavailable.","Сервис оплаты недоступен.","Platební služba není dostupná.","Сервіс оплати недоступний."))}/>
    <h2>{label("Pay securely with Stripe","Безопасная оплата через Stripe","Bezpečná platba přes Stripe","Безпечна оплата через Stripe")}</h2>
    <p>{label("Your payment goes directly to the organizer through Stripe Connect. TicketTreat charges no platform commission. Your QR ticket becomes valid only after Stripe confirms payment.",
    "Деньги поступают напрямую организатору через Stripe Connect. Комиссия TicketTreat — 0%. QR-билет активируется только после подтверждения оплаты Stripe.",
    "Platba jde přes Stripe Connect přímo pořadateli. Provize TicketTreat je 0 %. QR vstupenka se aktivuje až po potvrzení platby od Stripe.",
    "Платіж надходить організатору безпосередньо через Stripe Connect. Комісія TicketTreat — 0%. QR-квиток активується лише після підтвердження Stripe.")}</p>
    <p><strong>{label("Organizer","Организатор","Pořadatel","Організатор")}:</strong> {event.organizer||"—"}</p>
    {state?.seller&&<section className="state-card" aria-label={label("Ticket seller","Продавец билета","Prodávající vstupenky","Продавець квитка")}>
      <strong>{label("Ticket seller","Продавец билета","Prodávající vstupenky","Продавець квитка")}: {state.seller.legal_name}</strong>
      <p>IČO: {state.seller.ico}</p><p>{state.seller.address}</p>
      <p>{label("Refunds and complaints","Возвраты и претензии","Refundace a reklamace","Повернення та скарги")}: <a href={"mailto:"+state.seller.claims_email}>{state.seller.claims_email}</a></p>
      <p>{label("Your ticket contract is with this seller. TicketTreat provides the technical platform. Your statutory rights are unaffected.","Договор покупки заключается с этим продавцом. TicketTreat предоставляет техническую платформу. Законные права сохраняются.","Smlouvu o vstupence uzavíráte s tímto prodávajícím. TicketTreat poskytuje technickou platformu. Vaše zákonná práva zůstávají nedotčena.","Договір купівлі укладається з цим продавцем. TicketTreat надає технічну платформу. Законні права зберігаються.")}</p>
    </section>}
    {process.env.NEXT_PUBLIC_QA_RELAXED_AUTH==="true"&&event.id!==2&&<div className="state-card" role="status">
      <p>{label("This event belongs to another organizer. Stripe verification is specific to each seller; it does not enable payments for every event.",
        "У этого события другой организатор. Проверка Stripe относится только к конкретному продавцу, а не ко всем событиям.",
        "Tato akce patří jinému pořadateli. Ověření Stripe platí jen pro konkrétního prodejce, ne pro všechny akce.",
        "Ця подія належить іншому організатору. Перевірка Stripe діє лише для конкретного продавця, а не для всіх подій.")}</p>
      <Link href="/checkout/2" className="button button-outline">{label("Open the verified seller's 20 CZK test checkout",
        "Открыть тестовую оплату 20 CZK для проверенного организатора",
        "Otevřít testovací platbu 20 CZK pro ověřeného pořadatele",
        "Відкрити тестову оплату 20 CZK для перевіреного організатора")}</Link>
    </div>}
    {!guest ? <>
      <p>{label("Sign in with a verified account to pay.","Войди в подтверждённый аккаунт для оплаты.","Pro platbu se přihlas k ověřenému účtu.","Увійди в підтверджений акаунт для оплати.")}</p>
      <Link className="button button-primary" href="/login" onClick={rememberBooking}>{label("Sign in","Войти","Přihlásit se","Увійти")}</Link>
    </>:<>
      {!state&&<p role="status">{label("Checking payment availability…","Проверяем доступность оплаты…","Kontrolujeme dostupnost platby…","Перевіряємо можливість оплати…")}</p>}
      {state?.status==="paid"&&<div role="status" className="state-card">
        <strong>{label("Payment verified — your QR ticket is ready.","Оплата проверена — QR-билет готов.","Platba potvrzena — QR vstupenka je připravena.","Оплату підтверджено — QR-квиток готовий.")}</strong>
        <p><Link href="/tickets">{label("My tickets","Мои билеты","Moje vstupenky","Мої квитки")}</Link></p>
      </div>}
      {state?.status==="needs_review"&&<div role="alert" className="state-card state-error">{label("Payment received, but ticket needs manual review. Contact support; do not pay again.","Платёж получен, но билет требует проверки. Напиши в поддержку, повторно не плати.","Platba dorazila, ale vstupenka čeká na kontrolu. Kontaktuj podporu; neplať znovu.","Платіж отримано, але квиток перевіряється. Звернись у підтримку; не плати повторно.")}</div>}
      {(state?.status==="creating"||state?.status==="open")&&<p role="status">{label("Checkout is in progress. Only a verified Stripe confirmation activates the ticket.","Оплата в процессе. Билет появится после подтверждения Stripe.","Platba probíhá. Vstupenka se aktivuje až po ověření od Stripe.","Платіж триває. Квиток з’явиться після підтвердження Stripe.")}</p>}
      {embedded&&<div className="tt-stripe-embedded"><div ref={checkoutRoot} aria-label={label("Secure payment form","Безопасная форма оплаты","Zabezpečený platební formulář","Безпечна форма оплати")}/>
        <button type="button" className="button button-outline" onClick={()=>setEmbedded(null)}>{label("Hide payment form","Скрыть форму оплаты","Skrýt platební formulář","Приховати оплату")}</button></div>}
      {state&&state.status!=="paid"&&state.status!=="needs_review"&&<>
        {!state.available&&<p role="status">{process.env.NEXT_PUBLIC_QA_RELAXED_AUTH==="true"?
          qaUnavailable(state.unavailable_reason):label("Online payment for this event is not enabled yet.","Онлайн-оплата этого события пока не подключена.","Online platba pro tuto akci ještě není dostupná.","Онлайн-оплата цієї події поки недоступна.")}</p>}
        {state.available&&!stripeReady&&<p role="status">{label(
          "Waiting for the secure Stripe payment script. If this does not clear, check browser content blockers and reload.",
          "Ожидаем загрузку Stripe. Если сообщение не исчезает, проверь блокировщики содержимого в браузере и обнови страницу.",
          "Čekáme na zabezpečený skript Stripe. Pokud zpráva nezmizí, zkontrolujte blokování obsahu a obnovte stránku.",
          "Очікуємо на завантаження Stripe. Якщо повідомлення не зникає, перевірте блокувальники в браузері й оновіть сторінку.")}</p>}
        {offer&&!embedded&&<section className="state-card">
          <h3>{language==="cs"?"Podmínky nákupu":"Purchase terms"}</h3>
          {offer.release.test_only&&<p role="status">TEST ONLY / POUZE TEST</p>}
          <p>{offer.event.title} · {offer.event.location} · {new Date(offer.event.starts_at).toLocaleString(language==="cs"?"cs-CZ":"en-GB",{timeZone:"Europe/Prague"})}</p>
          <p>{offer.seller.legal_name} · IČO {offer.seller.ico} · {offer.seller.address}</p>
          <p><strong>{language==="cs"?"Celkem včetně poplatků":"Total including fees"}: {(offer.amount_minor/100).toFixed(2)} {offer.currency}</strong></p>
          <p>{offer.release.version}</p>
          <div className="tt-finance-contract" style={{whiteSpace:"pre-wrap"}}>{offer.release.terms[offerLanguage].body}</div>
          <button type="button" className="button button-outline" onClick={()=>{const url=URL.createObjectURL(new Blob([offer.release.terms[offerLanguage].body],{type:"text/plain;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="purchase-terms-"+offer.release.version+".txt";a.click();URL.revokeObjectURL(url);}}>{language==="cs"?"Uložit podmínky":"Save terms"}</button>
          <label><input type="checkbox" checked={offerAccepted} onChange={e=>setConfirmedQuote(e.target.checked?offer.quote_sha256+":"+offerLanguage:"")}/>{language==="cs"?"Seznámil/a jsem se s podmínkami nákupu a celkovou cenou.":"I have reviewed the purchase terms and total price."}</label>
        </section>}
        {!embedded&&<button type="button" className="button button-primary" disabled={busy||!stripeReady||!state.available||event.is_cancelled||event.spots_left===0||Boolean(offer&&!offerAccepted)} onClick={()=>void startStripe()}>
          {busy?label("Preparing…","Подготовка…","Připravuji…","Підготовка…"):label("Continue to payment","Перейти к оплате","Pokračovat k platbě","Перейти до оплати")}
        </button>}
      </>}
    </>}
    <p className="tt-legal-at-collection"><Link href="/terms">{language==="ru"?"Условия использования":language==="cs"?"Obchodní podmínky":language==="uk"?"Умови користування":"Terms of Service"}</Link> · <Link href="/privacy-policy">{language==="ru"?"Политика конфиденциальности":language==="cs"?"Zásady ochrany osobních údajů":language==="uk"?"Політика конфіденційності":"Privacy Policy"}</Link></p>
    {error&&<p className="state-card state-error" role="alert">{error}</p>}
  </section>;
}
