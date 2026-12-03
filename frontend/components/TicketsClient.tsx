"use client";
import {EventTitle} from "@/lib/use-event-translation";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { useLanguage } from "@/components/LanguageProvider";
import { getDemoTickets, getMyAttendance } from "@/lib/api";
import type {AttendanceHistory} from "@/lib/api";
import { eventDisplayDate, formatDate } from "@/lib/format";
import { t, localeForLanguage } from "@/lib/i18n";
import {userFacingError} from "@/lib/user-facing-errors";
import { getVerifiedTelegramSession, restoreGuest } from "@/lib/session";
import type { TicketTreatEvent, DemoGuest, DemoTicket } from "@/lib/types";
import {PageFaq} from "@/components/premium/PageFaq";

export function TicketsClient() {
  const {language} = useLanguage();
  const [guest, setGuest] = useState<DemoGuest | null>(null);
  const [tickets, setTickets] = useState<DemoTicket[]>([]);
  const [attendance,setAttendance]=useState<AttendanceHistory|null>(null);
  const [loading, setLoading] = useState(true);
  const [botEvents, setBotEvents] = useState<TicketTreatEvent[]>([]);
  const [error, setError] = useState("");
  const [history, setHistory] = useState(false);
  const words = {
    cs:["Nadcházející","Historie","Zatím tu nejsou žádné vstupenky.","Prohlédnout akce","Zatím žádné minulé rezervace.","Čeká na potvrzení pořadatele","Dřívější registrace","Přihlásit se"],
    en:["Upcoming","History","No upcoming tickets yet.","Find an event","No past bookings yet.","Awaiting organizer confirmation","Existing registration","Sign in"],
    ru:["Предстоящие","История","Пока нет предстоящих билетов.","Найти событие","Пока нет прошлых записей.","Ожидает подтверждения организатора","Существующая запись","Войти"],
    uk:["Майбутні","Історія","Поки немає майбутніх квитків.","Знайти подію","Поки немає минулих записів.","Очікує підтвердження організатора","Наявна реєстрація","Увійти"]
  }[language];
  const day = (date:Date, timeZone:string) => new Intl.DateTimeFormat("sv-SE", {timeZone}).format(date);
  const today = day(new Date(), "Europe/Prague");
  const ticketEvents = new Set(tickets.filter(ticket => ticket.ticket_status === "active").map(ticket => ticket.event_id));
  const rows = [
    ...tickets.map(ticket => ({event:ticket.event, ticket})),
    ...botEvents.filter(event => !ticketEvents.has(event.id)).map(event => ({event, ticket:null}))
  ].map(({event, ticket}) => {
    const start = event?.starts_at ? eventDisplayDate(event.starts_at) : null;
    const dated = start && Number.isFinite(start.date.getTime()) ? start : null;
    const cancelled = Boolean(event?.is_cancelled || ticket?.ticket_status === "cancelled");
    const past = Boolean(cancelled || ticket?.checked_in_at || (dated && day(dated.date, dated.timeZone) < today));
    return {event, ticket, cancelled, past, time:dated?.date.getTime() ?? Infinity};
  }).filter(row => row.past === history).sort((a,b) => history ? b.time-a.time : a.time-b.time);

  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const [guest, telegram] = await Promise.all([
          restoreGuest(), getVerifiedTelegramSession(),
        ]);
        if (!live) return;
        setGuest(guest);
        if (telegram) setBotEvents(telegram.bot_registrations);
        if (guest) {
          const items = await getDemoTickets(guest.access_token);
          if (live) setTickets(items);
          void getMyAttendance().then(history=>{if(live)setAttendance(history)}).catch(()=>{});
        }
      } catch (err) {
        if (live) setError(err instanceof Error ? err.message : "Authentication error");
      } finally {
        if (live) setLoading(false);
      }
    }
    void load();
    return () => {live = false;};
  }, []);

  return (
    <div className="app-shell">
      <AppHeader />
      <main className="page">
        <section className="section-heading">
          <div><h1>{t(language, "tickets")}</h1>{guest && <p>{guest.first_name}, {guest.visits} {language==="cs"?"návštěv":language==="ru"?"посещений":language==="uk"?"відвідувань":"check-ins"}</p>}</div>
        </section>

        {loading ? <div className="state-card">{t(language, "loading")}</div> :
          <>
          {error && <div className="state-card state-error" role="alert">{userFacingError(error,language)}</div>}
          <Link href="/payments" className="button button-outline">{language==="cs"?"Platby a vrácení peněz":language==="ru"?"Платежи и возвраты":language==="uk"?"Платежі та повернення":"Payments & refunds"}</Link>
          <div className="profile-actions" style={{marginBottom: "clamp(16px, 2vw, 20px)"}} role="group" aria-label={t(language,"tickets")}>
            {[false,true].map((past,i)=><button type="button" key={words[i]} aria-pressed={past===history}
              className={past===history?"button button-primary":"button button-outline"} onClick={()=>setHistory(past)}>{words[i]}</button>)}
          </div>
          {!error && !rows.length && <section className="panel"><p>{history ? words[4] : words[2]}</p>
            {!history && <div className="tt-btn-row"><Link className="button button-primary" href="/#events">{words[3]}</Link>
            {!guest && <Link className="button button-outline" href="/login">{words[7]}</Link>}</div>}
          </section>}
          <div className="ticket-list">{rows.map(({event,ticket,cancelled})=>{
            const label = cancelled ? t(language,"cancelledTicket") : ticket?.checked_in_at ? t(language,"checkedIn")
              : (ticket?.payment_status ?? event?.payment_status)==="pending" ? words[5] : ticket ? t(language,"ticket") : words[6];
            return <Link className="ticket-row" key={ticket ? "ticket-"+ticket.id : "event-"+event?.id}
              href={ticket ? `/tickets/${ticket.id}` : `/events/${event?.id}`}>
              <div><small>{label}</small><h3>{event ? <EventTitle event={event}/> : t(language,"ticket")}</h3><p>{formatDate(event?.starts_at ?? null,language)}</p></div>
              <span className="button button-outline">{t(language, ticket ? "viewTicket" : "details")}</span>
            </Link>;
          })}</div>
          {history&&attendance&&<section className="panel" style={{marginTop:20}}>
            <h2>{language==="ru"?"История посещений":language==="cs"?"Historie návštěv":language==="uk"?"Історія відвідувань":"Attendance history"}</h2>
            <p>{attendance.visit_count} {language==="cs"?"návštěv":language==="ru"?"посещений":language==="uk"?"відвідувань":"check-ins"} {attendance.visit_count>=attendance.limited_to?(language==="cs"?"(posledních 100)":language==="ru"?"(последние 100)":language==="uk"?"(останні 100)":"(last 100)"):""}</p>
            {attendance.history.map((item,i)=><div key={`${item.event_id}-${i}`} className="participant-row">
              <div><strong>{item.title}</strong><small>{item.location||""}</small></div>
              <small>{new Date(item.checked_in_at).toLocaleString(localeForLanguage(language))}</small>
            </div>)}
          </section>}

          </>}
<PageFaq topic="tickets"/>
      </main>
    </div>
  );
}
