"use client";

import Link from "next/link";
import {useCallback, useEffect, useState} from "react";
import {AppHeader} from "@/components/AppHeader";
import {useLanguage} from "@/components/LanguageProvider";
import {downloadBuyerPaymentDocument, getBuyerPaymentHistory, getBuyerPurchaseTerms} from "@/lib/api";
import type {BuyerPayment, BuyerPaymentDocument} from "@/lib/api";
import {localeForLanguage} from "@/lib/i18n";

const COPY = {
  en: {title:"Payments & refunds",intro:"Your verified ticket purchases and refunds in one place.",
    back:"My tickets",payment:"Payment",refund:"Refund",paid:"Paid",refunded:"Refunded",
    partial:"Partially refunded",review:"Under review",amount:"Paid amount",refundedAmount:"Total refunded",
    history:"Refund history",confirmation:"Payment confirmation (PDF)",refundConfirmation:"Refund confirmation (PDF)",
    empty:"No paid purchases yet",emptyDetail:"When you pay for a ticket, your payment and any refunds will appear here.",
    auth:"Sign in to see your payments and refunds.",signIn:"Sign in",more:"Show more",loading:"Loading payments…",
    failure:"Could not load your payment history. Please try again.",downloadError:"Could not download the document. Please try again.",
    retry:"Try again",notice:"These confirmations document provider-verified transactions; they are not VAT invoices or tax receipts."},
  cs: {title:"Platby a vrácení peněz",intro:"Přehled ověřených nákupů vstupenek a vrácených plateb.",
    back:"Moje vstupenky",payment:"Platba",refund:"Vrácení peněz",paid:"Zaplaceno",refunded:"Vráceno",
    partial:"Částečně vráceno",review:"Probíhá kontrola",amount:"Zaplacená částka",refundedAmount:"Celkem vráceno",
    history:"Historie vrácení",confirmation:"Potvrzení platby (PDF)",refundConfirmation:"Potvrzení vrácení (PDF)",
    empty:"Zatím žádné placené nákupy",emptyDetail:"Po zaplacení vstupenky zde najdete platbu i případná vrácení peněz.",
    auth:"Pro zobrazení plateb a vrácení peněz se přihlaste.",signIn:"Přihlásit se",more:"Zobrazit další",loading:"Načítání plateb…",
    failure:"Historii plateb se nepodařilo načíst. Zkuste to znovu.",downloadError:"Dokument se nepodařilo stáhnout. Zkuste to znovu.",
    retry:"Zkusit znovu",notice:"Potvrzení dokládají transakce ověřené poskytovatelem; nejsou daňovým dokladem ani fakturou s DPH."},
  ru: {title:"Платежи и возвраты",intro:"Все подтверждённые покупки билетов и возвраты в одном месте.",
    back:"Мои билеты",payment:"Оплата",refund:"Возврат",paid:"Оплачено",refunded:"Возвращено",
    partial:"Частичный возврат",review:"На проверке",amount:"Сумма оплаты",refundedAmount:"Всего возвращено",
    history:"История возвратов",confirmation:"Подтверждение оплаты (PDF)",refundConfirmation:"Подтверждение возврата (PDF)",
    empty:"Оплаченных покупок пока нет",emptyDetail:"После оплаты билета здесь появятся платёж и возможные возвраты.",
    auth:"Войдите в аккаунт, чтобы увидеть оплаты и возвраты.",signIn:"Войти",more:"Показать ещё",loading:"Загружаем платежи…",
    failure:"Не удалось загрузить историю платежей. Попробуйте ещё раз.",downloadError:"Не удалось скачать документ. Попробуйте ещё раз.",
    retry:"Повторить",notice:"Это подтверждения операций от платёжной системы, не налоговые счета или НДС-фактуры."},
  uk: {title:"Платежі та повернення",intro:"Підтверджені покупки квитків і повернення коштів в одному місці.",
    back:"Мої квитки",payment:"Оплата",refund:"Повернення",paid:"Сплачено",refunded:"Повернено",
    partial:"Частково повернено",review:"На перевірці",amount:"Сума оплати",refundedAmount:"Усього повернено",
    history:"Історія повернень",confirmation:"Підтвердження оплати (PDF)",refundConfirmation:"Підтвердження повернення (PDF)",
    empty:"Оплачених покупок поки немає",emptyDetail:"Після оплати квитка тут з'являться платіж і можливі повернення.",
    auth:"Увійдіть в акаунт, щоб побачити платежі та повернення.",signIn:"Увійти",more:"Показати ще",loading:"Завантажуємо платежі…",
    failure:"Не вдалося завантажити історію платежів. Спробуйте ще раз.",downloadError:"Не вдалося завантажити документ. Спробуйте ще раз.",
    retry:"Повторити",notice:"Це підтвердження операцій платіжної системи, а не податкові рахунки чи ПДВ-накладні."},
} as const;

function money(minor:number,currency:string,locale:string):string {
  try {
    return new Intl.NumberFormat(locale,{style:"currency",currency}).format(minor/100);
  } catch {
    return `${(minor/100).toFixed(2)} ${currency}`;
  }
}

function dateTime(value:string,locale:string):string {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "—" : date.toLocaleString(locale,{dateStyle:"medium",timeStyle:"short"});
}

export function BuyerPaymentsClient() {
  const {language} = useLanguage();
  const copy = COPY[language];
  const locale = localeForLanguage(language);
  const [items,setItems] = useState<BuyerPayment[]>([]);
  const [busy,setBusy] = useState(true);
  const [more,setMore] = useState(false);
  const [offset,setOffset] = useState<number|null>(null);
  const [unauthorized,setUnauthorized] = useState(false);
  const [error,setError] = useState("");
  const [downloading,setDownloading] = useState("");

  const load = useCallback(async (page:number) => {
    if (page===0) setBusy(true);
    else setMore(true);
    setError("");
    try {
      const result = await getBuyerPaymentHistory(page);
      setItems(previous => page===0 ? result.payments : [...previous,...result.payments]);
      setOffset(result.has_more ? result.next_offset : null);
      setUnauthorized(false);
    } catch (cause) {
      if ((cause as Error & {status?:number}).status===401) setUnauthorized(true);
      else setError("load");
    } finally {
      setBusy(false);
      setMore(false);
    }
  },[]);

  useEffect(()=>{void load(0);},[load]);

  async function download(payment:BuyerPayment,doc:BuyerPaymentDocument) {
    const key=`${payment.id}:${doc.id}`;
    setDownloading(key);
    setError("");
    try {
      const blob=await downloadBuyerPaymentDocument(payment.id,doc.id);
      const url=URL.createObjectURL(blob);
      const anchor=document.createElement("a");
      anchor.href=url;
      anchor.download=`${doc.number.replace(/[^a-zA-Z0-9_-]/g,"-")}.pdf`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(()=>URL.revokeObjectURL(url),60_000);
    } catch {
      setError("download");
    } finally {
      setDownloading("");
    }
  }

  return <div className="app-shell">
    <AppHeader/>
    <main className="page tt-buyer-payments">
      <Link className="back-link" href="/tickets">← {copy.back}</Link>
      <section className="section-heading tt-buyer-payments-heading">
        <div><h1>{copy.title}</h1><p>{copy.intro}</p></div>
      </section>
      {unauthorized ? <section className="tt-payment-empty">
        <p>{copy.auth}</p><Link className="button button-primary" href="/profile">{copy.signIn} →</Link>
      </section> : <>
        {error && <div role="alert" className="state-card state-error">
          {error==="download" ? copy.downloadError : copy.failure}
          {error==="load" && <button type="button" className="button button-outline" onClick={()=>void load(offset??0)}>{copy.retry}</button>}
        </div>}
        {busy ? <div className="state-card" role="status">{copy.loading}</div> :
          items.length===0 && !error ? <section className="tt-payment-empty">
            <h2>{copy.empty}</h2><p>{copy.emptyDetail}</p><Link href="/tickets" className="button button-outline">{copy.back} →</Link>
          </section> : null}
        <div className="tt-payment-list">
          {items.map(payment=>{
            const status = payment.status==="refunded" ? copy.refunded :
              payment.status==="partially_refunded" ? copy.partial :
              payment.status==="needs_review" ? copy.review : copy.paid;
            return <article key={payment.id} className="tt-payment-card">
              <div className="tt-payment-card-head">
                <div><small>{copy.payment} · {dateTime(payment.paid_at,locale)}</small>
                  <h2>{payment.event_title}</h2></div>
                <span className={`tt-payment-badge tt-payment-${payment.status}`}>{status}</span>
              </div>
              <div className="tt-payment-values">
                <div><small>{copy.amount}</small><strong>{money(payment.amount_minor,payment.currency,locale)}</strong></div>
                {payment.refunded_minor>0 && <div><small>{copy.refundedAmount}</small>
                  <strong>{money(payment.refunded_minor,payment.currency,locale)}</strong></div>}
              </div>
              {payment.purchase_terms_available && <button type="button" className="tt-payment-pdf" onClick={async()=>{try{const result=await getBuyerPurchaseTerms(payment.id);const url=URL.createObjectURL(new Blob([result.text],{type:"text/plain;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="tickettreat-purchase-"+payment.id+".txt";a.click();URL.revokeObjectURL(url);}catch{setError("download");}}}>{language==="cs"?"Stáhnout podmínky nákupu":"Download purchase terms"}</button>}
              {payment.payment_document && <button type="button" className="tt-payment-pdf"
                disabled={Boolean(downloading)} onClick={()=>void download(payment,payment.payment_document!)}>
                ↓ {copy.confirmation}
              </button>}
              {payment.refunds.length>0 && <section className="tt-payment-refunds">
                <h3>{copy.history}</h3>
                {payment.refunds.map((refund,index)=><div key={`${payment.id}-${index}`} className="tt-payment-refund-row">
                  <div><strong>{money(refund.amount_minor,payment.currency,locale)}</strong>
                    <small>{dateTime(refund.occurred_at,locale)}</small></div>
                  {refund.document && <button type="button" className="tt-payment-pdf"
                    disabled={Boolean(downloading)} onClick={()=>void download(payment,refund.document!)}>
                    ↓ {copy.refundConfirmation}
                  </button>}
                </div>)}
              </section>}
            </article>;
          })}
        </div>
        {offset!==null && !busy && <button type="button" className="button button-outline tt-payment-more"
          disabled={more} onClick={()=>void load(offset)}>{more ? copy.loading : copy.more}</button>}
        <p className="tt-payment-notice">{copy.notice}</p>
      </>}
    </main>
  </div>;
}
