import Link from "next/link";
import type {Metadata} from "next";
import {AppHeader} from "@/components/AppHeader";

export const metadata:Metadata={
  title:"Organizer guidelines | Pravidla pro pořadatele",
  description:"TicketTreat event formats, application review criteria and reconsideration in Czech and English.",
  alternates:{canonical:"/organizer/rules"},
};

export default function OrganizerRulesPage(){
  return <div className="app-shell">
    <AppHeader/>
    <main className="page tt-legal-page">
      <Link href="/organizer/apply" className="back-link">Žádost pořadatele / Organizer application</Link>
      <p className="eyebrow">TICKETTREAT / ORGANIZERS</p>
      <h1 className="tt-legal-title">Pravidla pro pořadatele / Organizer guidelines</h1>
      <p className="tt-legal-language-note"><a href="#cs">Čeština</a> · <a href="#en">English</a></p>
      <article id="cs" lang="cs" className="tt-legal-content">
        <h2>Pravidla pro pořadatele</h2>
        <p>TicketTreat se zaměřuje především na menší společenské, komunitní, tematické a zážitkové akce.</p>
        <h3>1. Zaměření a formáty akcí</h3>
        <p>Podporujeme například společenská a studentská setkání, tematické večírky, menší propagační akce, workshopy a hudebně tematické večery. Taneční akce a doprovodná hudba jsou možné, pokud hlavním účelem není hudební vystoupení nebo akce navázaná na konkrétního interpreta či koncert.</p>
        <p>V aktuální fázi naše služby nejsou určeny pro koncerty, koncertně zaměřené hudební festivaly a DJ show, turné, křty alb a singlů zaměřené na konkrétního interpreta ani afterparty spojené s interpretem nebo koncertem.</p>
        <p>Rozhodující je skutečný účel a program akce, nikoli název akce či povolání pořadatele. Hraniční formáty posuzujeme individuálně; samotná přítomnost hudby není důvodem k odmítnutí.</p>
        <h3>2. Posuzování žádostí</h3>
        <p>Žádosti posuzujeme individuálně a podle stejných věcných kritérií: soulad formátu se zaměřením platformy, provozní možnosti, pravdivost a dostatečnost údajů a právní a bezpečnostní požadavky. Nerozhodujeme podle osobních charakteristik pořadatelů ani návštěvníků. Pokud potřebujeme upřesnění, můžeme požádat o doplnění informací.</p>
        <h3>3. Rozhodnutí a přezkum</h3>
        <p>Pokud žádost neschválíme, sdělíme konkrétní důvod. O přezkum můžete požádat prostřednictvím <Link href="/support">podpory TicketTreat</Link>. Při jiném formátu akce nebo změně okolností můžete podat novou žádost. Tím nejsou dotčeny vaše zákonné prostředky nápravy. Neschválení formátu samo o sobě neznamená blokaci účastnického účtu.</p>
        <p>Schválení pořadatele samo o sobě nezaručuje dostupnost online plateb, které podléhají samostatným podmínkám a ověření. Další informace: <Link href="/terms">obchodní podmínky</Link> a <Link href="/privacy-policy">ochrana osobních údajů</Link>.</p>
        <Link href="/organizer/apply?lang=cs" className="button button-outline">Zpět k žádosti</Link>
      </article>
      <article id="en" lang="en" className="tt-legal-content">
        <h2>Organizer guidelines</h2>
        <p>TicketTreat focuses primarily on smaller social, community, themed and experience-based events.</p>
        <h3>1. Focus and event formats</h3>
        <p>Examples of eligible formats include social and student gatherings, themed parties, small promotional events, workshops and music-themed evenings. Dance events and accompanying music may be eligible when the principal purpose is not a musical performance or an event linked to a particular artist or concert.</p>
        <p>At this stage our services are not intended for concerts, concert-led music festivals and DJ shows, tours, artist-focused album or single launches, or afterparties associated with an artist or concert.</p>
        <p>We assess the actual purpose and programme, rather than the event name or the organizer's profession. Borderline formats are reviewed individually; the presence of music alone is not a reason to decline an application.</p>
        <h3>2. Application review</h3>
        <p>Applications are reviewed individually against consistent objective criteria: alignment of the event format with our focus, operational capabilities, accuracy and sufficiency of information, and legal and safety requirements. Decisions are not based on personal characteristics of organizers or attendees. We may request additional information when clarification is necessary.</p>
        <h3>3. Decisions and reconsideration</h3>
        <p>If we decline an application, we communicate the specific reason. You may request reconsideration through <Link href="/support">TicketTreat support</Link>. For a different event format or changed circumstances, you may submit a new application. Your statutory remedies remain unaffected. Declining an event format does not itself block a participant account.</p>
        <p>Organizer approval does not itself guarantee access to online payments, which are subject to separate conditions and verification. See also our <Link href="/terms">Terms of Service</Link> and <Link href="/privacy-policy">Privacy Policy</Link>.</p>
        <Link href="/organizer/apply?lang=en" className="button button-outline">Back to application</Link>
      </article>
    </main>
  </div>;
}
