"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {eventAdminText} from "@/lib/event-admin-i18n";
import {userFacingError} from "@/lib/user-facing-errors";
import { getCheckinAccess,scanPilotTicket,type CheckinAccess } from "@/lib/api";
import { getWebToken } from "@/lib/session";
import type { DemoTicket } from "@/lib/types";

function extractToken(value: string): string {
  // Existing QR codes must remain scannable after the brand migration.
  const raw = value.trim();
  for (const prefix of ["TICKETTREAT:TICKET:", "CROWDLY:TICKET:"]) {
    if (raw.startsWith(prefix)) return raw.slice(prefix.length);
  }
  return raw;
}

export function CheckInClient() {
  const {language}=useLanguage();
  const tr=(phrase:string)=>eventAdminText(language,phrase);
  const [manual, setManual] = useState("");
  const [result, setResult] = useState<DemoTicket | null>(null);
  const [scanOutcome,setScanOutcome]=useState<"success"|"duplicate"|"error"|null>(null);
  const [toastVisible,setToastVisible]=useState(false);
  const [feedbackTick,setFeedbackTick]=useState(0);
  const [message, setMessage] = useState("");
  const scanBusy = useRef(false);
  const lastDecoded = useRef<{value:string;at:number}|null>(null);
  // Wait until the old camera stream and its DOM elements are released
  // before starting a replacement scanner (notably necessary on iOS).
  const teardown = useRef<Promise<void>>(Promise.resolve());
  const submitLatest = useRef<(value:string)=>Promise<void>>(async()=>{});
  const [submitting,setSubmitting]=useState(false);
  const [scanCycle,setScanCycle]=useState(0);
  const [scanning,setScanning]=useState(false);
  const [cameraError,setCameraError]=useState(false);
  const [access,setAccess]=useState<CheckinAccess|null>(null);
  const [accessLoading,setAccessLoading]=useState(true);
  const [selectedEventId,setSelectedEventId]=useState<number|null>(null);
  const canScan=Boolean(access&&(access.can_scan_all||access.events.length>0));
  const copy={
    en:{event:"Scanning event",all:"All events (global administrator)",noAccess:"No active check-in assignments. Ask the event organizer to grant access to your verified TicketTreat account.",instructions:"Sign in to the same account that received the invitation. Select the event, allow camera access, and scan guests' ticket QR codes. A previously used ticket must not be admitted again.",profile:"Go to profile",loading:"Loading…"},
    cs:{event:"Akce pro kontrolu",all:"Všechny akce (hlavní správce)",noAccess:"Nemáte přidělený přístup ke skeneru. Požádejte pořadatele, aby oprávnění udělil vašemu ověřenému účtu TicketTreat.",instructions:"Přihlaste se účtem, kterému byl přístup udělen. Vyberte akci, povolte fotoaparát a skenujte QR kódy. Již použitou vstupenku znovu nepouštějte.",profile:"Přejít na profil",loading:"Načítání…"},
    ru:{event:"Мероприятие для проверки",all:"Все мероприятия (главный администратор)",noAccess:"Нет доступа к сканеру. Попроси организатора назначить твой подтверждённый TicketTreat-аккаунт.",instructions:"Войди в аккаунт, на который назначен доступ. Выбери мероприятие, разреши камеру и сканируй QR. Билет, уже отмеченный на входе, повторно пропускать нельзя.",profile:"Открыть профиль",loading:"Загрузка…"},
    uk:{event:"Подія для перевірки",all:"Усі події (головний адміністратор)",noAccess:"Немає доступу до сканера. Попросіть організатора призначити ваш підтверджений TicketTreat-акаунт.",instructions:"Увійдіть у акаунт, якому надали доступ. Оберіть подію, дозвольте камеру та скануйте QR. Уже використаний квиток повторно не пропускайте.",profile:"Відкрити профіль",loading:"Завантаження…"},
  }[language];
  const feedbackCopy={
    en:{success:"ENTRY CONFIRMED",successHelp:"Ticket accepted. Admit this guest.",duplicate:"TICKET ALREADY USED",duplicateHelp:"Do not admit again. Ask the organizer if assistance is needed.",error:"CHECK-IN NOT CONFIRMED",errorHelp:"Do not admit until the ticket has been verified successfully."},
    cs:{success:"VSTUP POTVRZEN",successHelp:"Vstupenka přijata. Host může vstoupit.",duplicate:"VSTUPENKA JIŽ POUŽITA",duplicateHelp:"Znovu nevpouštějte. V případě potřeby kontaktujte pořadatele.",error:"VSTUP NEPOTVRZEN",errorHelp:"Host nesmí vstoupit, dokud kontrola úspěšně neproběhne."},
    ru:{success:"ВХОД ПОДТВЕРЖДЁН",successHelp:"Билет принят. Гостя можно пропускать.",duplicate:"БИЛЕТ УЖЕ ИСПОЛЬЗОВАН",duplicateHelp:"Повторный вход запрещён. При необходимости обратитесь к организатору.",error:"ВХОД НЕ ПОДТВЕРЖДЁН",errorHelp:"Не пропускайте гостя до успешной проверки билета."},
    uk:{success:"ВХІД ПІДТВЕРДЖЕНО",successHelp:"Квиток прийнято. Гостя можна пропускати.",duplicate:"КВИТОК УЖЕ ВИКОРИСТАНО",duplicateHelp:"Повторний вхід заборонено. За потреби зверніться до організатора.",error:"ВХІД НЕ ПІДТВЕРДЖЕНО",errorHelp:"Не пропускайте гостя до успішної перевірки квитка."},
  }[language];
  const feedbackTitle=scanOutcome?feedbackCopy[scanOutcome]:"";
  const feedbackHelp=scanOutcome?feedbackCopy[`${scanOutcome}Help`]:"";
  const feedbackIcon=scanOutcome==="success"?"✓":scanOutcome==="duplicate"?"×":"!";

  useEffect(()=>{
    if(!toastVisible)return;
    const timeout=window.setTimeout(()=>setToastVisible(false),4000);
    return()=>window.clearTimeout(timeout);
  },[toastVisible,feedbackTick]);

  useEffect(()=>{
    let active=true;
    const token=getWebToken();
    if(!token){setAccessLoading(false);setMessage(userFacingError(new Error("login_required"),language));return;}
    getCheckinAccess(token).then(result=>{
      if(!active)return;
      setAccess(result);
      const requested=Number(new URLSearchParams(window.location.search).get("event")||0);
      setSelectedEventId(result.events.some(row=>row.id===requested)?requested:
        result.can_scan_all?null:result.events[0]?.id??null);
    }).catch(e=>{if(active){setAccess(null);setMessage(userFacingError(e,language));}})
      .finally(()=>{if(active)setAccessLoading(false);});
    return()=>{active=false;};
  },[language]);

  async function submit(value: string) {
    const token = extractToken(value);
    if (!token || scanBusy.current) return;
    scanBusy.current=true;
    setSubmitting(true);
    // A previous green result must never remain visible while checking another ticket.
    setScanOutcome(null);
    setToastVisible(false);
    setResult(null);
    setMessage("");
    try {
      const session = getWebToken();
      if (!session) throw new Error("login_required");
      const response = await scanPilotTicket(session, token, selectedEventId);
      setResult(response.ticket);
      setScanOutcome(response.status==="checked_in"?"success":"duplicate");
      setMessage(response.status==="already_checked_in"?
        tr("Билет уже использован! Повторный проход запрещён."):tr("Check-in successful"));
      setManual("");
    } catch (e) {
      setMessage(userFacingError(e,language));
      setScanOutcome("error");
    } finally {
      setFeedbackTick(value=>value+1);
      setToastVisible(true);
      scanBusy.current=false;
      setSubmitting(false);
    }
  }

  // Camera callbacks always use the current UI language without restarting
  // the camera whenever a check-in updates the component state.
  submitLatest.current=submit;

  useEffect(()=>{
    if(!canScan||accessLoading)return;
    let disposed=false;
    let scanner:import("html5-qrcode").Html5Qrcode|null=null;
    lastDecoded.current=null;
    const ready=teardown.current.then(async()=>{
      if(disposed)return;
      const {Html5Qrcode}=await import("html5-qrcode");
      if(disposed)return;
      scanner=new Html5Qrcode("tickettreat-qr-reader");
      try {
        await scanner.start(
          {facingMode:"environment"},
          {fps:10,qrbox:(width:number,height:number)=>{
            const side=Math.max(150,Math.min(250,Math.floor(Math.min(width,height)*.70)));
            return {width:side,height:side};
          }},
          decodedText=>{
            // Do NOT stop the camera on a scan. Success or failure must leave
            // the reader usable for the next attendee immediately.
            const value=extractToken(decodedText);
            if(disposed||scanBusy.current||!value)return;
            const recent=lastDecoded.current;
            const now=Date.now();
            if(recent?.value===value&&now-recent.at<15000)return;
            lastDecoded.current={value,at:now};
            void submitLatest.current(value);
          },
          ()=>{},
        );
        if(!disposed){setScanning(true);setCameraError(false);}
      }catch{
        if(!disposed){setScanning(false);setCameraError(true);}
      }
    }).catch(()=>{
      if(!disposed){setScanning(false);setCameraError(true);}
    });
    return ()=>{
      disposed=true;
      // Serialize async start/stop/clear to avoid WebKit camera races and
      // reusing a mutated html5-qrcode container on retries/navigation.
      teardown.current=ready.then(async()=>{
        if(!scanner)return;
        try{await scanner.stop();}catch{/* Camera may not have started. */}
        try{scanner.clear();}catch{/* Reader was already cleared. */}
      }).catch(()=>{});
    };
  },[scanCycle,canScan,accessLoading]);

  return (
    <div className="app-shell">
      <AppHeader />
      <main className="page narrow-page">
        <div className="admin-heading"><div><span className="status status-demo">CHECK-IN</span><h1>{tr("Scan TicketTreat ticket")}</h1><p>{tr("Camera scanner + manual fallback.")}</p></div></div>
        {accessLoading?<div className="state-card">{copy.loading}</div>:!canScan?
          <section className="panel form-stack"><p role="status">{message||copy.noAccess}</p>
            <Link href="/profile" className="button button-primary">{copy.profile}</Link>
          </section>:<>
        <section className="panel form-stack">
          <label>{copy.event}
            <select value={selectedEventId??""} onChange={e=>{lastDecoded.current=null;setSelectedEventId(e.target.value?Number(e.target.value):null);setScanOutcome(null);setToastVisible(false);setResult(null);setMessage("");}}>
              {access?.can_scan_all&&<option value="">{copy.all}</option>}
              {access?.events.map(event=><option key={event.id} value={event.id}>{event.title}</option>)}
            </select>
          </label>
          <p className="form-note">{copy.instructions}</p>
        </section>
        <section className="panel tt-checkin-panel" aria-label={tr("Сканер билетов")}>
          <div className="tt-checkin-camera">
            <div id="tickettreat-qr-reader" className="scanner-box" />
          </div>
          <div className="tt-checkin-camera-status" role="status" aria-live="polite">
            <span className="tt-checkin-camera-indicator" aria-hidden="true"/>
            <span>{scanning?tr("Камера сканирует QR-код"):cameraError?tr("Камера недоступна, используй ручной ввод"):tr("Подключение камеры…")}</span>
          </div>
          {scanOutcome&&<div className={`tt-checkin-feedback tt-checkin-feedback--${scanOutcome}`}
            role={scanOutcome==="success"?"status":"alert"} aria-atomic="true" data-testid="checkin-feedback">
            <span className="tt-checkin-feedback-icon" aria-hidden="true">{feedbackIcon}</span>
            <div className="tt-checkin-feedback-body">
              <strong>{feedbackTitle}</strong>
              <p>{feedbackHelp}</p>
              {result&&<small>{[result.guest?.first_name,result.guest?.last_name].filter(Boolean).join(" ")} · {result.code}</small>}
              {scanOutcome==="error"&&message&&<small>{message}</small>}
            </div>
          </div>}
          <div className="tt-checkin-controls">
            <div className="tt-checkin-manual">
              <label htmlFor="tickettreat-manual-token">{language==="cs"?"Kód vstupenky nebo QR token":language==="en"?"Ticket code or QR token":tr("QR-код билета: ручной ввод")}</label>
              <input id="tickettreat-manual-token" value={manual}
                onChange={(e) => setManual(e.target.value)}
                placeholder="TT-7A3D5C9E2B"
                autoComplete="off" />
            </div>
            <div className="tt-checkin-buttons">
              <button type="button" className="button button-primary"
                disabled={submitting||!manual.trim()} onClick={() => void submit(manual)}>{tr("Check in")}</button>
              <button type="button" className="button button-outline" disabled={submitting}
                onClick={()=>{setScanning(false);setCameraError(false);setScanCycle(v=>v+1);}}>
                {tr("Перезапустить камеру")}
              </button>
            </div>
          </div>
        </section>
        {result && (
          <section className="panel checkin-result">
            <h2>{result.guest?.first_name} {result.guest?.last_name}</h2>
            <p>{result.event?.title}</p>
            <strong>{result.code}</strong>
          </section>
        )}
        {scanOutcome&&toastVisible&&<div className={`tt-checkin-toast tt-checkin-toast--${scanOutcome}`}
          aria-hidden="true" data-testid="checkin-toast">
          <span className="tt-checkin-toast-icon">{feedbackIcon}</span>
          <span>{feedbackTitle}</span>
        </div>}
        </>}
      </main>
    </div>
  );
}
