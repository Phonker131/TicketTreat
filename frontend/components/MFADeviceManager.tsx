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

const HELP:Record<LanguageCode,Record<string,string>>={
  en:{connected:"Connected devices",full:"You have reached the limit. Remove a device to add another.",first:"Step 1 of 3 — Verify that it is you",second:"Step 2 of 3 — Set up your new phone",third:"Step 3 of 3 — Confirm the new phone",key:"Manual setup key (keep private)",newKey:"Use the authenticator app on the NEW device, not the existing one. Enter this key manually or use the button below.",notActive:"The new authenticator will not work until you confirm its six-digit code below.",removeWarning:"This authenticator will stop working immediately. You need the password and a code from another connected device to remove it.",loadError:"Could not load connected authenticators.",retry:"Try again",showForm:"Add another authenticator",hideForm:"Close setup",freshCode:"Use a fresh code; previously used codes cannot be accepted."},
  cs:{connected:"Připojená zařízení",full:"Dosáhli jste limitu. Pro přidání dalšího zařízení nejprve jedno odeberte.",first:"Krok 1 ze 3 — Ověřte svou totožnost",second:"Krok 2 ze 3 — Nastavte nový telefon",third:"Krok 3 ze 3 — Potvrďte nový telefon",key:"Ruční nastavovací klíč (uchovejte v tajnosti)",newKey:"Použijte ověřovací aplikaci na NOVÉM zařízení, nikoliv na stávajícím. Zadejte klíč ručně nebo použijte tlačítko níže.",notActive:"Nový ověřovač nebude fungovat, dokud nepotvrdíte jeho šestimístný kód.",removeWarning:"Toto zařízení přestane okamžitě fungovat. K odebrání potřebujete heslo a kód z jiného připojeného zařízení.",loadError:"Připojená ověřovací zařízení se nepodařilo načíst.",retry:"Zkusit znovu",showForm:"Přidat další ověřovací zařízení",hideForm:"Zavřít nastavení",freshCode:"Použijte nový kód; již použité kódy nelze přijmout."},
  ru:{connected:"Подключено устройств",full:"Лимит устройств достигнут. Чтобы подключить другое, сначала отключи одно из существующих.",first:"Шаг 1 из 3 — Подтверди, что это ты",second:"Шаг 2 из 3 — Настрой новый телефон",third:"Шаг 3 из 3 — Подтверди новый телефон",key:"Ключ для ручной настройки (не передавай никому)",newKey:"Открой приложение-аутентификатор на НОВОМ устройстве, а не на старом. Введи ключ вручную или используй кнопку ниже.",notActive:"Новый телефон не заработает, пока не подтвердишь шестизначный код с него.",removeWarning:"Это устройство сразу перестанет работать. Для удаления нужны пароль и код с другого подключённого устройства.",loadError:"Не удалось загрузить список аутентификаторов.",retry:"Повторить",showForm:"Добавить аутентификатор",hideForm:"Закрыть настройку",freshCode:"Используй новый код: ранее введённые коды не принимаются."},
  uk:{connected:"Підключено пристроїв",full:"Досягнуто ліміту пристроїв. Щоб додати інший, спочатку відключіть один із наявних.",first:"Крок 1 із 3 — Підтвердьте особу",second:"Крок 2 із 3 — Налаштуйте новий телефон",third:"Крок 3 із 3 — Підтвердьте новий телефон",key:"Ключ для ручного налаштування (не передавайте нікому)",newKey:"Відкрийте автентифікатор на НОВОМУ пристрої, а не на старому. Введіть ключ вручну або скористайтеся кнопкою нижче.",notActive:"Новий пристрій не працюватиме, доки ви не підтвердите шестизначний код із нього.",removeWarning:"Цей пристрій негайно перестане працювати. Для видалення потрібні пароль і код з іншого підключеного пристрою.",loadError:"Не вдалося завантажити автентифікатори.",retry:"Повторити",showForm:"Додати автентифікатор",hideForm:"Закрити налаштування",freshCode:"Використовуйте новий код; раніше використані коди не приймаються."}
};

export function MFADeviceManager({language,onChanged}:{language:LanguageCode;onChanged:(action:"added"|"removed")=>Promise<void>}){
  const t=WORDS[language];
  const h=HELP[language];
  const [devices,setDevices]=useState<MFADeviceList|null>(null);
  const [loaded,setLoaded]=useState(false);
  const [adding,setAdding]=useState(false);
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
      .catch(e=>{if(alive)setError(e instanceof Error?e.message:String(e));})
      .finally(()=>{if(alive)setLoaded(true);});
    return()=>{alive=false;};
  },[]);
  async function retry(){
    setError("");setLoaded(false);
    try{setDevices(await getMFADevices());}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setLoaded(true);}
  }
  async function start(e:FormEvent){
    e.preventDefault();setBusy(true);setError("");setNotice("");
    try{
      setPending(await startMFADevice(label,password,currentCode));setAdding(false);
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
      await onChanged("added");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function remove(e:FormEvent){
    e.preventDefault();if(!removeId)return;
    setBusy(true);setError("");
    try{
      setDevices(await removeMFADevice(removeId,removePassword,otherCode));
      setRemoveId(null);setRemovePassword("");setOtherCode("");setNotice(t.removed);
      await onChanged("removed");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="panel form-stack" aria-label={t.title}>
    <h2>{t.title}</h2><p className="form-note">{t.intro}</p>
    {error&&<div className="state-card state-error" role="alert">{userFacingError(error,language)}</div>}
    {notice&&<div className="success-banner" role="status">{notice}</div>}
    {!devices?loaded?<div className="form-stack"><p>{h.loadError}</p><button type="button" className="button button-outline" onClick={()=>void retry()}>{h.retry}</button></div>:<p className="form-note" role="status">{t.wait}</p>:<>
      <p className="form-note">{h.connected}: <strong>{devices.devices.length} / {devices.maximum}</strong></p>
      <ul className="tt-organizer-notice-list">
        {devices.devices.map(device=><li className="panel" key={device.id}>
          <strong>{device.id==="primary"?t.primary:device.label}</strong>{" "}
          {devices.devices.length>1&&<button className="button button-outline" type="button"
            disabled={busy} onClick={()=>{setRemoveId(device.id);setAdding(false);setPending(null);setError("");}}>{t.remove}</button>}
        </li>)}
      </ul>
    </>}
    {removeId?<form className="form-stack" onSubmit={remove}>
      <h3>{t.removeTitle}</h3>
      <p className="form-note">{h.removeWarning}</p>
      <label>{t.password}<input required type="password" autoComplete="current-password" value={removePassword} onChange={e=>setRemovePassword(e.target.value)}/></label>
      <label>{t.other}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={otherCode} onChange={e=>setOtherCode(e.target.value)}/></label>
      <button className="button button-primary" disabled={busy}>{t.removeConfirm}</button>
      <button type="button" className="button button-outline" onClick={()=>{setRemoveId(null);setRemovePassword("");setOtherCode("");}}>{t.cancel}</button>
    </form>:pending?<div className="form-stack">
      <h3>{h.second}</h3>
      <p className="form-note">{h.newKey}</p>
      <p><strong>{h.key}</strong></p>
      <code style={{wordBreak:"break-all"}}>{pending.secret}</code>
      <a className="button button-outline" href={pending.otpauth_url}>{t.open}</a>
      <form className="form-stack" onSubmit={confirm}>
        <h3>{h.third}</h3>
        <p className="form-note">{h.notActive} {t.setup}</p>
        <label>{t.code}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={newCode} onChange={e=>setNewCode(e.target.value)}/></label>
        <button className="button button-primary" disabled={busy}>{t.confirm}</button>
        <button type="button" className="button button-outline" onClick={()=>{setPending(null);setNewCode("");}}>{t.cancel}</button>
      </form>
    </div>:devices&&devices.devices.length>=devices.maximum?<p className="form-note" role="status">{h.full}</p>:devices&&!adding?<button className="button button-primary" type="button" onClick={()=>setAdding(true)}>{h.showForm}</button>:devices&&<form className="form-stack" onSubmit={start}>
      <h3>{h.first}</h3>
      <label>{t.label}<input required maxLength={48} value={label} onChange={e=>setLabel(e.target.value)}/></label>
      <label>{t.password}<input required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
      <label>{t.existing}<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={currentCode} onChange={e=>setCurrentCode(e.target.value)}/></label>
      <p className="form-note">{h.freshCode}</p>
      <button className="button button-primary" disabled={busy}>{t.start}</button>
      <button className="button button-outline" type="button" disabled={busy} onClick={()=>{setAdding(false);setPassword("");setCurrentCode("");}}>{h.hideForm}</button>
    </form>}
  </section>;
}
