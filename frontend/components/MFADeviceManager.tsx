"use client";

import {FormEvent,useEffect,useState} from "react";
import {confirmMFADevice,getMFADevices,removeMFADevice,startMFADevice,
  type MFADeviceEnrollment,type MFADeviceList} from "@/lib/api";
import {userFacingError} from "@/lib/user-facing-errors";
import type {LanguageCode} from "@/lib/types";

const WORDS:Record<LanguageCode,Record<string,string>>={
  en:{title:"Organizer authenticator devices",intro:"Several independent authenticators can open this organizer account. Everyone shares the same password and audit identity. Use separate team accounts if you need to identify each person.",add:"Connect another device",label:"Device name (e.g. colleague's phone)",password:"TicketTreat password",existing:"Current code from an already connected device",start:"Generate a separate authenticator key",setup:"Enter this new key ONLY on the device you are adding. It expires after ten minutes.",confirm:"Confirm new device",code:"Six-digit code from the new device",remove:"Remove",removeTitle:"Remove an authenticator",other:"Six-digit code from a DIFFERENT connected device",removeConfirm:"Remove this device",cancel:"Cancel",success:"Device added. Verify your session again.",removed:"Device removed. Verify your session again.",primary:"Primary authenticator",limit:"Maximum devices",wait:"Loading devices…",open:"Open authenticator app"},
  cs:{title:"Ověřovací zařízení pořadatele",intro:"Několik nezávislých ověřovacích aplikací může otevřít stejný účet pořadatele. Sdílíte heslo i historii činností. Pro přiřazení akcí jednotlivým lidem používejte samostatné týmové účty.",add:"Připojit další zařízení",label:"Název zařízení (např. telefon kolegy)",password:"Heslo TicketTreat",existing:"Aktuální kód z již připojeného zařízení",start:"Vytvořit samostatný ověřovací klíč",setup:"Tento nový klíč zadejte POUZE na přidávaném zařízení. Platí deset minut.",confirm:"Potvrdit nové zařízení",code:"Šestimístný kód z nového zařízení",remove:"Odebrat",removeTitle:"Odebrat ověřovací zařízení",other:"Šestimístný kód z JINÉHO připojeného zařízení",removeConfirm:"Odebrat toto zařízení",cancel:"Zrušit",success:"Zařízení přidáno. Znovu ověřte relaci.",removed:"Zařízení odebráno. Znovu ověřte relaci.",primary:"Hlavní ověřovací aplikace",limit:"Maximální počet zařízení",wait:"Načítání zařízení…",open:"Otevřít ověřovací aplikaci"},
  ru:{title:"Устройства 2FA организатора",intro:"Несколько независимых устройств могут открывать этот аккаунт организатора. Пароль и история действий общие. Для индивидуальной ответственности лучше отдельные аккаунты команды.",add:"Подключить другое устройство",label:"Название устройства (например, телефон коллеги)",password:"Пароль TicketTreat",existing:"Текущий код уже подключённого устройства",start:"Создать независимый ключ",setup:"Добавь новый ключ ТОЛЬКО на подключаемом устройстве. Он действует десять минут.",confirm:"Подтвердить устройство",code:"Шестизначный код нового устройства",remove:"Отключить",removeTitle:"Удалить устройство",other:"Шестизначный код ДРУГОГО подключённого устройства",removeConfirm:"Отключить это устройство",cancel:"Отмена",success:"Устройство добавлено. Пройди 2FA повторно.",removed:"Устройство отключено. Пройди 2FA повторно.",primary:"Основной аутентификатор",limit:"Максимум устройств",wait:"Загружаем устройства…",open:"Открыть приложение-аутентификатор"},
  uk:{title:"Пристрої 2FA організатора",intro:"Кілька незалежних пристроїв можуть відкривати цей акаунт організатора. Пароль та історія дій спільні. Для особистої відповідальності краще окремі акаунти команди.",add:"Підключити інший пристрій",label:"Назва пристрою (наприклад, телефон колеги)",password:"Пароль TicketTreat",existing:"Поточний код уже підключеного пристрою",start:"Створити незалежний ключ",setup:"Додайте новий ключ ЛИШЕ на новому пристрої. Він діє десять хвилин.",confirm:"Підтвердити пристрій",code:"Шестизначний код нового пристрою",remove:"Відключити",removeTitle:"Видалити пристрій",other:"Шестизначний код ІНШОГО підключеного пристрою",removeConfirm:"Відключити пристрій",cancel:"Скасувати",success:"Пристрій додано. Повторіть перевірку 2FA.",removed:"Пристрій відключено. Повторіть перевірку 2FA.",primary:"Основний автентифікатор",limit:"Максимум пристроїв",wait:"Завантажуємо пристрої…",open:"Відкрити автентифікатор"}
};

export function MFADeviceManager({language,onChanged}:{language:LanguageCode;onChanged:()=>Promise<void>}){
  const t=WORDS[language];
  const [devices,setDevices]=useState<MFADeviceList|null>(null);
  const [pending,setPending]=useState<MFADeviceEnrollment|null>(null);
  const [label,setLabel]=useState("");
  const [password,setPassword]=useState("");
  const [currentCode,setCurrentCode]=useState("");
  const [newCode,setNewCode]=useState("");
  const [removeId,setRemoveId]=useState<string|null>(null);
  const [removePassword,setRemovePassword]=useState("");
  const [otherCode,setOtherCode]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  useEffect(()=>{
    let alive=true;
    getMFADevices().then(data=>{if(alive)setDevices(data);})
      .catch(e=>{if(alive)setError(e instanceof Error?e.message:String(e));});
    return()=>{alive=false;};
  },[]);
  async function start(e:FormEvent){
    e.preventDefault();setBusy(true);setError("");setNotice("");
    try{
      setPending(await startMFADevice(label,password,currentCode));
      setPassword("");setCurrentCode("");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function confirm(e:FormEvent){
    e.preventDefault();if(!pending)return;
    setBusy(true);setError("");
    try{
      setDevices(await confirmMFADevice(pending.device_id,newCode));
      setPending(null);setNewCode("");setLabel("");setNotice(t.success);
      await onChanged();
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function remove(e:FormEvent){
    e.preventDefault();if(!removeId)return;
    setBusy(true);setError("");
    try{
      setDevices(await removeMFADevice(removeId,removePassword,otherCode));
      setRemoveId(null);setRemovePassword("");setOtherCode("");setNotice(t.removed);
      await onChanged();
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="panel form-stack">
    <h2>{t.title}</h2><p className="form-note">{t.intro}</p>
    {error&&<div className="state-card state-error" role="alert">{userFacingError(error,language)}</div>}
    {notice&&<div className="success-banner" role="status">{notice}</div>}
    {!devices?<p className="form-note">{t.wait}</p>:<>
      <p className="form-note">{t.limit}: {devices.maximum}</p>
      <ul className="tt-organizer-notice-list">
        {devices.devices.map(device=><li className="panel" key={device.id}>
          <strong>{device.id==="primary"?t.primary:device.label}</strong>{" "}
          {devices.devices.length>1&&<button className="button button-outline" type="button"
            disabled={busy} onClick={()=>{setRemoveId(device.id);setPending(null);setError("");}}>{t.remove}</button>}
        </li>)}
      </ul>
    </>}
    {removeId?<form className="form-stack" onSubmit={remove}>
      <h3>{t.removeTitle}</h3>
      <label>{t.password}<input required type="password" autoComplete="current-password" value={removePassword} onChange={e=>setRemovePassword(e.target.value)}/></label>
      <label>{t.other}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={otherCode} onChange={e=>setOtherCode(e.target.value)}/></label>
      <button className="button button-primary" disabled={busy}>{t.removeConfirm}</button>
      <button type="button" className="button button-outline" onClick={()=>{setRemoveId(null);setRemovePassword("");setOtherCode("");}}>{t.cancel}</button>
    </form>:pending?<div className="form-stack">
      <h3>{t.setup}</h3>
      <code style={{wordBreak:"break-all"}}>{pending.secret}</code>
      <a className="button button-outline" href={pending.otpauth_url}>{t.open}</a>
      <form className="form-stack" onSubmit={confirm}>
        <label>{t.code}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={newCode} onChange={e=>setNewCode(e.target.value)}/></label>
        <button className="button button-primary" disabled={busy}>{t.confirm}</button>
        <button type="button" className="button button-outline" onClick={()=>{setPending(null);setNewCode("");}}>{t.cancel}</button>
      </form>
    </div>:devices&&devices.devices.length<devices.maximum&&<form className="form-stack" onSubmit={start}>
      <h3>{t.add}</h3>
      <label>{t.label}<input required maxLength={48} value={label} onChange={e=>setLabel(e.target.value)}/></label>
      <label>{t.password}<input required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
      <label>{t.existing}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={currentCode} onChange={e=>setCurrentCode(e.target.value)}/></label>
      <button className="button button-primary" disabled={busy}>{t.start}</button>
    </form>}
  </section>;
}
