"use client";
import {LoginArt} from "@/components/premium/LoginArt";
import {ProfileHome,ProfilePass} from "@/components/premium/ProfileHome";
import {BroadcastPreferences} from "@/components/BroadcastPreferences";
import {ProfileAwards} from "@/components/ProfileAwards";

import Link from "next/link";
import {takeBooking} from "@/lib/booking-return";
import {GoogleSignIn} from "@/components/GoogleSignIn";
import {FacebookSignIn} from "@/components/FacebookSignIn";
import {TelegramSignIn} from "@/components/TelegramSignIn";
import {getTelegramWebApp} from "@/lib/telegram";
import { FormEvent, useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {CheckInAccessCard} from "@/components/CheckInAccessCard";
import { getVerifiedTelegramSession } from "@/lib/session";
import { useLanguage } from "@/components/LanguageProvider";
import {userFacingError} from "@/lib/user-facing-errors";
import { getStoredGuestToken, clearWebAuth, getWebToken, restoreWebProfile, setWebAuth, storeGuest } from "@/lib/session";
import { getWebProfile, loginWebAccount, logoutWebAccount, signupWebAccount, updateWebProfile, changeWebPassword, logoutAllWebSessions, getWebSessions, requestEmailVerification, confirmAccountEmail, requestPasswordReset, confirmPasswordReset, getMailStatus, requestQuickSignup, linkTelegramToWebsite, startTelegramAccountLink, getTelegramAccountLinkStatus, claimTelegramAccountLink, elevateMFA, requestTelegramEmailAttach, confirmTelegramEmailAttach, approveTelegramBrowserLogin } from "@/lib/api";
import type { LanguageCode, TelegramAuthResult, WebProfile } from "@/lib/types";

const COPY: Record<LanguageCode, Record<string, string>> = {
  ru: {
    title:"Мой профиль", login:"Войти",signup:"Регистрация",first:"Имя",last:"Фамилия",
    email:"Электронная почта",password:"Пароль (не менее 12 символов)",phone:"Телефон",
    instagram:"Instagram (необязательно)",contact:"Предпочтительный способ связи",
    save:"Сохранить изменения",saving:"Сохраняем…",loading:"Загрузка…",
    logout:"Выйти",welcome:"С возвращением!",create:"Создать аккаунт",need:"Один аккаунт TicketTreat для всех билетов. Выберите доступный способ входа.",
    note:"Подтверждение email и восстановление пароля работают только при настроенном почтовом провайдере. Используй уникальный пароль.",
    visits:"Посещений",tickets:"Мои билеты",profile:"Данные профиля",
    accountCreated:"Аккаунт создан.",updated:"Профиль обновлён.",required:"Заполни обязательные поля.",
    emailUsed:"На этот email уже зарегистрирован аккаунт. Попробуй войти.",
    credentials:"Неверный email или пароль.",rate:"Слишком много попыток. Повтори через 10 минут.",
    authExpired:"Сессия истекла. Войди повторно.",back:"К событиям",passwordHint:"Пароль нужен для входа с другого устройства.",
  },
  en: {
    title:"My profile",login:"Log in",signup:"Sign up",first:"First name",last:"Last name",
    email:"Email",password:"Password (at least 12 characters)",phone:"Phone",
    instagram:"Instagram (optional)",contact:"Preferred contact method",save:"Save changes",
    saving:"Saving…",loading:"Loading…",logout:"Log out",welcome:"Welcome back!",
    create:"Create account",need:"One TicketTreat account for every event and ticket. Choose an available sign-in method.",
    note:"Email verification and password recovery require a configured email provider. Use a unique password.",
    visits:"Check-ins",tickets:"My tickets",profile:"Profile details",
    accountCreated:"Account created.",updated:"Profile updated.",required:"Complete the required fields.",
    emailUsed:"An account with this email already exists. Try logging in.",
    credentials:"Invalid email or password.",rate:"Too many attempts. Try again in 10 minutes.",
    authExpired:"Session expired. Log in again.",back:"Back to events",passwordHint:"Use this password when logging in on another device.",
  },
  cs: {
    title:"Můj profil",login:"Přihlásit se",signup:"Registrace",first:"Jméno",last:"Příjmení",
    email:"E-mail",password:"Heslo (alespoň 12 znaků)",phone:"Telefon",
    instagram:"Instagram (nepovinné)",contact:"Preferovaný kontakt",save:"Uložit změny",
    saving:"Ukládání…",loading:"Načítání…",logout:"Odhlásit se",welcome:"Vítej zpět!",
    create:"Vytvořit účet",need:"Jeden účet TicketTreat pro všechny akce a vstupenky. Vyberte dostupný způsob přihlášení.",
    note:"Ověření e-mailu a obnovení hesla vyžadují aktivní e-mailovou službu.",
    visits:"Návštěvy",tickets:"Moje vstupenky",profile:"Údaje profilu",
    accountCreated:"Účet vytvořen.",updated:"Profil aktualizován.",required:"Vyplň povinná pole.",
    emailUsed:"Účet s tímto e-mailem již existuje. Přihlas se.",
    credentials:"Nesprávný e-mail nebo heslo.",rate:"Příliš mnoho pokusů. Zkus to za 10 minut.",
    authExpired:"Přihlášení vypršelo. Přihlas se znovu.",back:"Zpět na události",passwordHint:"Toto heslo použiješ při přihlášení z jiného zařízení.",
  },
  uk: {
    title:"Мій профіль",login:"Увійти",signup:"Реєстрація",first:"Ім’я",last:"Прізвище",
    email:"Електронна пошта",password:"Пароль (не менше 12 символів)",phone:"Телефон",
    instagram:"Instagram (необов’язково)",contact:"Бажаний спосіб зв’язку",
    save:"Зберегти зміни",saving:"Зберігаємо…",loading:"Завантаження…",
    logout:"Вийти",welcome:"З поверненням!",create:"Створити акаунт",
    need:"Один акаунт TicketTreat для всіх квитків. Виберіть доступний спосіб входу.",
    note:"Підтвердження email і відновлення пароля потребують налаштованої пошти. Використовуй унікальний пароль.",
    visits:"Відвідувань",tickets:"Мої квитки",profile:"Дані профілю",
    accountCreated:"Акаунт створено.",updated:"Профіль оновлено.",required:"Заповни обов’язкові поля.",
    emailUsed:"Акаунт з таким email уже існує. Спробуй увійти.",
    credentials:"Невірний email або пароль.",rate:"Забагато спроб. Повтори через 10 хвилин.",
    authExpired:"Сесія завершилась. Увійди повторно.",back:"До подій",passwordHint:"Використовуй цей пароль для входу з іншого пристрою.",
  },
};

const PROFILE_UI: Record<LanguageCode, Record<string, string>> = {
  "en": {
    "roleParticipant": "Participant",
    "roleOrganizer": "Organizer",
    "confirmTelegram": "Confirm account connection",
    "linkConfirmed": "✓ Accounts linked. Return to the website to see your tickets.",
    "linkExplain": "Confirm connecting your existing account. Never share the link.",
    "linkInsideBot": "Open the original invitation in the app to verify your identity.",
    "confirmLink": "Confirm link",
    "telegramTitle": "Connect existing account",
    "telegramLinked": "Account connected. Your tickets and bookings are shared.",
    "telegramNotLinked": "Connect your existing account without losing tickets. Confirmation is required.",
    "linkCurrent": "Connect existing account",
    "linkViaBot": "Continue in the original app",
    "linkWaiting": "Confirm the connection in the original app. The link expires in 10 minutes.",
    "securityConfirmation": "Security confirmation",
    "mfaExplanation": "Connecting an organizer account requires two-factor authentication.",
    "mfaSetupFirst": "Set up your authenticator first, then retry linking.",
    "mfaSetup": "Set up two-factor authentication",
    "mfaCode": "Six-digit authenticator code",
    "mfaVerifyLink": "Verify and connect account",
    "mfaManage": "Manage two-factor authentication",
    "verifyEmailTitle": "Verify email",
    "verifyEmailHelp": "Request a code and enter it here. Existing accounts can verify without losing tickets.",
    "sendCode": "Send code",
    "emailCode": "Email code",
    "confirmEmail": "Confirm email",
    "emailVerified": "Email verified",
    "organizerDashboard": "Organizer dashboard",
    "accountSecurity": "Account security",
    "passwordWarning": "Changing your password signs out all other devices.",
    "currentPassword": "Current password",
    "newPassword": "New password (12+ characters)",
    "confirmPassword": "Confirm new password",
    "changePassword": "Change password",
    "googlePasswordHint": "For a Google-created account, set a password through email recovery before enrolling in two-factor authentication.",
    "twoFactor": "Two-factor authentication",
    "becomeOrganizer": "Become an organizer",
    "activeSessions": "Active sessions",
    "signOutEverywhere": "Sign out everywhere",
    "telegramVerified": "Account verified",
    "telegramSignedIn": "You are signed in. Your existing registrations appear in My tickets.",
    "telegramSeparate": "Sign in below only to connect another existing account.",
    "passwordRecovery": "Password recovery",
    "recoveryHint": "If the account exists, a reset code will be sent to this address. This also verifies the email.",
    "mailUnavailable": "We can't send verification emails right now. Please try later. You can contact TicketTreat Support if you need help.",
    "sendResetCode": "Send reset code",
    "resetPassword": "Reset password",
    "telegramSuccessfullyLinked": "Account successfully connected.",
    "telegramExpired": "Connection link expired. Start again from the original app.",
    "telegramOpenBot": "Open the original account connection link.",
    "mfaInvalidCode": "Invalid or already used code. Enter a new code from your authenticator.",
    "telegramOpenConfirm": "Open the original confirmation link in the app.",
    "telegramAccountsConnected": "Accounts are connected. All available tickets are shared.",
    "connectionFailed": "We couldn't load your profile. Check your connection and refresh the page. If it keeps happening, try again later.",
    "verificationSent": "Verification code sent.",
    "emailVerifiedNotice": "Email verified.",
    "passwordChanged": "Password updated. All other devices were signed out.",
    "passwordTooShort": "New password must be 12-128 characters.",
    "passwordMismatch": "Passwords do not match.",
    "sessionsConfirm": "Sign out of all devices?",
    "resetSent": "If an eligible account exists, a code was sent.",
    "resetComplete": "Password changed. Sign in with the new password."
  },
  "cs": {
    "roleParticipant": "Účastník",
    "roleOrganizer": "Pořadatel",
    "confirmTelegram": "Potvrzení propojení účtu",
    "linkConfirmed": "✓ Účty jsou propojeny. Vraťte se na web a otevřete vstupenky.",
    "linkExplain": "Potvrďte propojení stávajícího účtu. Odkaz nikomu neposílejte.",
    "linkInsideBot": "Otevřete původní pozvánku v aplikaci pro ověření identity.",
    "confirmLink": "Potvrdit propojení",
    "telegramTitle": "Propojení stávajícího účtu",
    "telegramLinked": "Účet je propojen. Vstupenky a rezervace jsou společné.",
    "telegramNotLinked": "Propojte stávající účet bez ztráty vstupenek. Propojení je nutné potvrdit.",
    "linkCurrent": "Propojit stávající účet",
    "linkViaBot": "Pokračovat v původní aplikaci",
    "linkWaiting": "Potvrďte propojení v původní aplikaci. Odkaz platí 10 minut.",
    "securityConfirmation": "Bezpečnostní ověření",
    "mfaExplanation": "Propojení účtu pořadatele vyžaduje dvoufaktorové ověření.",
    "mfaSetupFirst": "Nejprve nastavte ověřovací aplikaci a pak propojení opakujte.",
    "mfaSetup": "Nastavit dvoufaktorové ověření",
    "mfaCode": "Šestimístný kód z ověřovací aplikace",
    "mfaVerifyLink": "Ověřit a propojit účet",
    "mfaManage": "Spravovat dvoufaktorové ověření",
    "verifyEmailTitle": "Ověřit e-mail",
    "verifyEmailHelp": "Vyžádejte si kód a zadejte ho zde. Ověření stávajícího účtu zachová vaše vstupenky.",
    "sendCode": "Odeslat kód",
    "emailCode": "Kód z e-mailu",
    "confirmEmail": "Potvrdit e-mail",
    "emailVerified": "E-mail ověřen",
    "organizerDashboard": "Panel pořadatele",
    "accountSecurity": "Zabezpečení účtu",
    "passwordWarning": "Změna hesla odhlásí všechna ostatní zařízení.",
    "currentPassword": "Současné heslo",
    "newPassword": "Nové heslo (min. 12 znaků)",
    "confirmPassword": "Potvrdit nové heslo",
    "changePassword": "Změnit heslo",
    "googlePasswordHint": "U účtu vytvořeného přes Google si před zapnutím dvoufaktorového ověření nastavte heslo prostřednictvím obnovení e-mailem.",
    "twoFactor": "Dvoufaktorové ověření",
    "becomeOrganizer": "Stát se pořadatelem",
    "activeSessions": "Aktivní relace",
    "signOutEverywhere": "Odhlásit všechna zařízení",
    "telegramVerified": "Účet ověřen",
    "telegramSignedIn": "Jste přihlášeni. Stávající registrace najdete v sekci Moje vstupenky.",
    "telegramSeparate": "Níže se přihlaste jen pro propojení jiného stávajícího účtu.",
    "passwordRecovery": "Obnovení hesla",
    "recoveryHint": "Pokud účet existuje, odešleme na tuto adresu kód pro obnovení hesla, který také ověří e-mail.",
    "mailUnavailable": "Ověřovací e-maily teď nelze odeslat. Zkuste to později nebo kontaktujte podporu TicketTreat.",
    "sendResetCode": "Odeslat obnovovací kód",
    "resetPassword": "Obnovit heslo",
    "telegramSuccessfullyLinked": "Účet byl úspěšně propojen.",
    "telegramExpired": "Platnost odkazu vypršela. Začněte znovu v původní aplikaci.",
    "telegramOpenBot": "Otevřete původní odkaz na propojení účtu.",
    "mfaInvalidCode": "Neplatný nebo již použitý kód. Zadejte nový kód z ověřovací aplikace.",
    "telegramOpenConfirm": "Otevřete původní potvrzovací odkaz v aplikaci.",
    "telegramAccountsConnected": "Účty jsou propojeny. Dostupné vstupenky jsou společné.",
    "connectionFailed": "Profil nelze načíst. Zkontrolujte internet a obnovte stránku. Pokud problém trvá, zkuste to později.",
    "verificationSent": "Ověřovací kód byl odeslán.",
    "emailVerifiedNotice": "E-mail byl ověřen.",
    "passwordChanged": "Heslo bylo změněno. Ostatní zařízení byla odhlášena.",
    "passwordTooShort": "Nové heslo musí obsahovat 12-128 znaků.",
    "passwordMismatch": "Hesla se neshodují.",
    "sessionsConfirm": "Odhlásit všechna zařízení?",
    "resetSent": "Pokud existuje odpovídající účet, byl odeslán kód.",
    "resetComplete": "Heslo bylo změněno. Přihlaste se novým heslem."
  },
  "ru": {
    "roleParticipant": "Участник",
    "roleOrganizer": "Организатор",
    "confirmTelegram": "Подтверждение связи аккаунтов",
    "linkConfirmed": "✓ Аккаунты связаны. Вернись на сайт и открой «Мои билеты».",
    "linkExplain": "Подтверди связь аккаунтов. Не передавай ссылку.",
    "linkInsideBot": "Открой исходное приглашение в приложении.",
    "confirmLink": "Подтвердить привязку",
    "telegramTitle": "Связь существующего аккаунта",
    "telegramLinked": "Аккаунт связан. Билеты и бронирования общие.",
    "telegramNotLinked": "Свяжи существующий аккаунт без потери билетов.",
    "linkCurrent": "Связать аккаунт",
    "linkViaBot": "Продолжить в исходном приложении",
    "linkWaiting": "Подтверди связь в исходном приложении. Ссылка действует 10 минут.",
    "securityConfirmation": "Подтверждение безопасности",
    "mfaExplanation": "Для связи аккаунта организатора необходима 2FA.",
    "mfaSetupFirst": "Сначала подключи приложение-аутентификатор в настройках безопасности, затем повтори привязку.",
    "mfaSetup": "Настроить двухфакторную защиту",
    "mfaCode": "Шестизначный код из приложения-аутентификатора",
    "mfaVerifyLink": "Подтвердить связь аккаунта",
    "mfaManage": "Управление двухфакторной защитой",
    "verifyEmailTitle": "Подтвердить email",
    "verifyEmailHelp": "Отправь код подтверждения на почту и введи его здесь.",
    "sendCode": "Отправить код",
    "emailCode": "Код из письма",
    "confirmEmail": "Подтвердить email",
    "emailVerified": "Email подтверждён",
    "organizerDashboard": "Панель организатора",
    "accountSecurity": "Безопасность аккаунта",
    "passwordWarning": "После смены пароля все другие устройства будут разлогинены.",
    "currentPassword": "Текущий пароль",
    "newPassword": "Новый пароль (минимум 12 символов)",
    "confirmPassword": "Повтори новый пароль",
    "changePassword": "Сменить пароль",
    "googlePasswordHint": "Если аккаунт создан через Google, задай пароль через восстановление по email, чтобы включить двухфакторную защиту.",
    "twoFactor": "Двухфакторная аутентификация",
    "becomeOrganizer": "Стать организатором",
    "activeSessions": "Активных сессий",
    "signOutEverywhere": "Выйти на всех устройствах",
    "telegramVerified": "Аккаунт подтверждён",
    "telegramSignedIn": "Ты уже вошёл. Регистрации доступны в разделе билетов.",
    "telegramSeparate": "Войди ниже только для связи другого аккаунта.",
    "passwordRecovery": "Восстановление пароля",
    "recoveryHint": "Если аккаунт существует, на эту почту придёт код для сброса пароля. Код также подтверждает владение почтой.",
    "mailUnavailable": "Сейчас не получается отправить письмо с кодом. Попробуй позже или обратись в поддержку TicketTreat.",
    "sendResetCode": "Отправить код",
    "resetPassword": "Сбросить пароль",
    "telegramSuccessfullyLinked": "Аккаунт успешно связан.",
    "telegramExpired": "Ссылка истекла. Начни заново в исходном приложении.",
    "telegramOpenBot": "Открой исходную ссылку связи аккаунта.",
    "mfaInvalidCode": "Неверный или уже использованный код. Введи новый код из приложения-аутентификатора.",
    "telegramOpenConfirm": "Открой исходную ссылку подтверждения.",
    "telegramAccountsConnected": "Аккаунты связаны. Доступные билеты общие.",
    "connectionFailed": "Не удалось загрузить профиль. Проверь интернет и обнови страницу. Если не поможет, попробуй позже.",
    "verificationSent": "Код подтверждения отправлен.",
    "emailVerifiedNotice": "Email подтверждён.",
    "passwordChanged": "Пароль изменён. Все другие устройства вышли из аккаунта.",
    "passwordTooShort": "Новый пароль должен содержать 12-128 символов.",
    "passwordMismatch": "Пароли не совпадают.",
    "sessionsConfirm": "Завершить все сессии?",
    "resetSent": "Если адрес подтверждён, письмо отправлено.",
    "resetComplete": "Пароль изменён. Войди с новым паролем."
  },
  "uk": {
    "roleParticipant": "Учасник",
    "roleOrganizer": "Організатор",
    "confirmTelegram": "Підтвердження зв’язку акаунтів",
    "linkConfirmed": "✓ Акаунти пов’язані. Повернися на сайт і відкрий «Мої квитки».",
    "linkExplain": "Підтвердь зв’язок акаунтів. Не передавай посилання.",
    "linkInsideBot": "Відкрий початкове запрошення в застосунку.",
    "confirmLink": "Підтвердити прив’язку",
    "telegramTitle": "Зв’язок наявного акаунта",
    "telegramLinked": "Акаунт пов’язано. Квитки та бронювання спільні.",
    "telegramNotLinked": "Пов’яжи наявний акаунт без втрати квитків.",
    "linkCurrent": "Пов’язати акаунт",
    "linkViaBot": "Продовжити в початковому застосунку",
    "linkWaiting": "Підтвердь зв’язок у початковому застосунку. Посилання діє 10 хвилин.",
    "securityConfirmation": "Підтвердження безпеки",
    "mfaExplanation": "Для зв’язку акаунта організатора необхідна 2FA.",
    "mfaSetupFirst": "Спочатку налаштуй застосунок-автентифікатор, а потім повтори прив’язку.",
    "mfaSetup": "Налаштувати двофакторний захист",
    "mfaCode": "Шестизначний код із застосунку-автентифікатора",
    "mfaVerifyLink": "Підтвердити зв’язок акаунта",
    "mfaManage": "Керування двофакторним захистом",
    "verifyEmailTitle": "Підтвердити email",
    "verifyEmailHelp": "Замов код підтвердження електронною поштою та введи його тут. Квитки залишаться доступними.",
    "sendCode": "Надіслати код",
    "emailCode": "Код із листа",
    "confirmEmail": "Підтвердити email",
    "emailVerified": "Email підтверджено",
    "organizerDashboard": "Панель організатора",
    "accountSecurity": "Безпека акаунта",
    "passwordWarning": "Після зміни пароля всі інші пристрої буде від’єднано.",
    "currentPassword": "Поточний пароль",
    "newPassword": "Новий пароль (щонайменше 12 символів)",
    "confirmPassword": "Повтори новий пароль",
    "changePassword": "Змінити пароль",
    "googlePasswordHint": "Якщо акаунт створено через Google, встанови пароль за допомогою відновлення через email перед увімкненням двофакторного захисту.",
    "twoFactor": "Двофакторна автентифікація",
    "becomeOrganizer": "Стати організатором",
    "activeSessions": "Активних сеансів",
    "signOutEverywhere": "Вийти на всіх пристроях",
    "telegramVerified": "Акаунт підтверджено",
    "telegramSignedIn": "Ти вже увійшов. Реєстрації доступні у розділі квитків.",
    "telegramSeparate": "Увійди нижче лише для зв’язку іншого акаунта.",
    "passwordRecovery": "Відновлення пароля",
    "recoveryHint": "Якщо акаунт існує, на цю адресу надійде код для скидання пароля, який також підтвердить пошту.",
    "mailUnavailable": "Зараз не вдається надіслати лист із кодом. Спробуй пізніше або звернися до підтримки TicketTreat.",
    "sendResetCode": "Надіслати код",
    "resetPassword": "Скинути пароль",
    "telegramSuccessfullyLinked": "Акаунт успішно пов’язано.",
    "telegramExpired": "Посилання протерміноване. Почни знову в початковому застосунку.",
    "telegramOpenBot": "Відкрий початкове посилання зв’язку акаунта.",
    "mfaInvalidCode": "Невірний або вже використаний код. Введи новий код із застосунку-автентифікатора.",
    "telegramOpenConfirm": "Відкрий початкове посилання підтвердження.",
    "telegramAccountsConnected": "Акаунти пов’язані. Доступні квитки спільні.",
    "connectionFailed": "Не вдалося завантажити профіль. Перевір інтернет і онови сторінку. Якщо не допоможе, спробуй пізніше.",
    "verificationSent": "Код підтвердження надіслано.",
    "emailVerifiedNotice": "Email підтверджено.",
    "passwordChanged": "Пароль змінено. Інші пристрої вийшли з акаунта.",
    "passwordTooShort": "Новий пароль має містити 12-128 символів.",
    "passwordMismatch": "Паролі не збігаються.",
    "sessionsConfirm": "Завершити всі сеанси?",
    "resetSent": "Якщо відповідний акаунт існує, код надіслано.",
    "resetComplete": "Пароль змінено. Увійди з новим паролем."
  }
};

type ContactPreference = "email" | "phone" | "telegram" | "instagram";

const profileTabs = ["overview", "achievements", "broadcasts", "details", "connections", "security"] as const;
type ProfileTab = typeof profileTabs[number];
const profileTabLabels = {
  cs: {overview:"Přehled", achievements:"Ocenění", broadcasts:"Rozesílky", details:"Osobní údaje", connections:"Propojené účty", security:"Zabezpečení"},
  en: {overview:"Overview", achievements:"Achievements", broadcasts:"Broadcasts", details:"Personal details", connections:"Linked accounts", security:"Security"},
  ru: {overview:"Обзор", achievements:"Достижения", broadcasts:"Рассылки", details:"Личные данные", connections:"Связанные аккаунты", security:"Безопасность"},
  uk: {overview:"Огляд", achievements:"Досягнення", broadcasts:"Розсилки", details:"Особисті дані", connections:"Пов’язані акаунти", security:"Безпека"}
};

export function ProfileClient({screen="profile"}:{screen?:"profile"|"login"|"recovery"}) {
  const [activeTab, setActiveTab] = useState<ProfileTab>("overview");
  useEffect(()=>{
    if(new URLSearchParams(window.location.search).get("tab")==="broadcasts")setActiveTab("broadcasts");
  },[]);
  const {language} = useLanguage();
  const tr = COPY[language];
  const ui = PROFILE_UI[language];
  const displayMessage = (value:string) => value.startsWith('ui:') ? (ui[value.slice(3)] || tr[value.slice(3)] || value) : value;
  const [mode, setMode] = useState<"login"|"signup">("login");
  const [telegramProfile, setTelegramProfile] = useState<TelegramAuthResult|null>(null);
  const [telegramMigration,setTelegramMigration]=useState(false);
  const [profile, setProfile] = useState<WebProfile|null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [signupCodeSent,setSignupCodeSent]=useState(false);
  const [signupEmailCode,setSignupEmailCode]=useState("");
  const [signupPrivacyAccepted,setSignupPrivacyAccepted]=useState(false);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [sessionCount, setSessionCount] = useState<number | null>(null);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("");
  const [instagram, setInstagram] = useState("");
  const [contact, setContact] = useState<ContactPreference>("email");
  const [verificationCode,setVerificationCode]=useState("");

  const [mailReady,setMailReady]=useState<boolean|null>(null);
  const [resetCode,setResetCode]=useState("");
  const [resetPassword,setResetPassword]=useState("");
  const [accountRole, setAccountRole] = useState<"participant"|"organizer">("participant");
  const [linkRequest, setLinkRequest] = useState<{challenge:string;bot_link:string}|null>(null);
  const [incomingLink, setIncomingLink] = useState("");
  const [incomingBrowserLogin,setIncomingBrowserLogin]=useState("");
  const [browserLoginApproved,setBrowserLoginApproved]=useState(false);
  const [browserLoginPin,setBrowserLoginPin]=useState("");
  const [linkConfirmed, setLinkConfirmed] = useState(false);
  const [linkBusy, setLinkBusy] = useState(false);
  const [mfaLinkAction, setMfaLinkAction] = useState<"current"|"browser"|null>(null);
  const [mfaLinkSetup, setMfaLinkSetup] = useState(false);
  const [mfaLinkCode, setMfaLinkCode] = useState("");
  const [mfaLinkBusy, setMfaLinkBusy] = useState(false);
  // Linking two independently verified identities is opt-in, never implicit.
  const [connectOnLogin,setConnectOnLogin]=useState(false);
  const [pendingTelegramConnect,setPendingTelegramConnect]=useState(false);
  const [newTelegramEmail,setNewTelegramEmail]=useState("");
  const [newTelegramEmailCode,setNewTelegramEmailCode]=useState("");
  const [emailAttachSent,setEmailAttachSent]=useState(false);


  useEffect(() => {
    let mounted = true;
    void getVerifiedTelegramSession().then(tg => {
      if (mounted) setTelegramProfile(tg);
    }).catch(() => { /* Signed Telegram login is optional for browser users. */ });
    void getMailStatus().then(data=>{if(mounted)setMailReady(data.available===true);}).catch(()=>{if(mounted)setMailReady(false);});
    const pendingLink = new URLSearchParams(window.location.search).get("telegram_link") || "";
    if (/^[a-zA-Z0-9_-]{24,100}$/.test(pendingLink)) setIncomingLink(pendingLink);
    const browserLogin=new URLSearchParams(window.location.search).get("telegram_browser_login")||"";
    if(/^[A-Za-z0-9_-]{40,100}$/.test(browserLogin)) setIncomingBrowserLogin(browserLogin);
    // OIDC callbacks have already set the HttpOnly cookie on the server.
    // This browser marker is NOT a credential: validate the cookie via /auth/me.
    const callbackUrl = new URL(window.location.href);
    setTelegramMigration(callbackUrl.searchParams.get("telegram_migration")==="1");
    const telegramResult = callbackUrl.searchParams.get("telegram");
    const facebookResult = callbackUrl.searchParams.get("facebook");
    const existingWebMarker = Boolean(getWebToken());
    if (["google","telegram"].some(provider => callbackUrl.searchParams.get(provider) === "success")) {
      window.localStorage.setItem("tickettreat_web_auth", "browser-session");
    }
    const clearTelegramCallback = () => {
      if (!callbackUrl.searchParams.has("telegram")) return;
      callbackUrl.searchParams.delete("telegram");
      window.history.replaceState(window.history.state,"",
        callbackUrl.pathname+callbackUrl.search+callbackUrl.hash);
    };
    // Legacy Telegram callbacks must be consumed even when the provider is no
    // longer advertised in the public web sign-in choices.
    if (telegramResult === "failed" || telegramResult === "cancelled") {
      clearTelegramCallback();
      setError("ui:connectionFailed");
    }
    restoreWebProfile()
      .then((p) => {
        if (!mounted) return;
        if (p) {
          loadProfile(p);
          if(callbackUrl.searchParams.get("telegram_migration")==="1" && p.account.role==="global_admin")setActiveTab("connections");
          if (telegramResult==="success" && !p.email_verified) {
            clearTelegramCallback();
            setActiveTab("connections");
            setNotice(language==="cs"?"Dokončete převod účtu ověřením e-mailu.":"Complete your account migration by verifying your email.");
            return;
          }
          if (facebookResult==="success" && p.facebook_linked===true) {
            // Only a server-confirmed identity may show success, not the URL alone.
            const currentUrl=new URL(window.location.href);
            currentUrl.searchParams.delete("facebook");
            window.history.replaceState(window.history.state,"",currentUrl.pathname+currentUrl.search+currentUrl.hash);
            if(existingWebMarker)setActiveTab("connections");
          }
          if (screen==="login" || ["google","telegram","facebook"].some(provider=>callbackUrl.searchParams.get(provider)==="success")) {
            const next=takeBooking();
            if(next || screen==="login"){window.location.replace(next || "/profile");return;}
          }
          if (telegramResult === "success") {
            // Clear one-use status before any future logout, refresh or back-navigation.
            clearTelegramCallback();
            setError("");
            if (!existingWebMarker) {
              // Telegram-first login: the session is verified and the browser
              // marker now exists, so /tickets will resolve the same identity.
              window.location.replace("/tickets");
            } else {
              // Connecting Telegram to an already logged-in web account keeps
              // users in Account security, instead of redirecting unexpectedly.
              setNotice("ui:telegramSuccessfullyLinked");
            }
          }
        } else if (screen==="profile" && !callbackUrl.search && !getTelegramWebApp()?.initData) {
          window.location.replace("/login");
        } else if (telegramResult === "success") {
          // A success redirect without a valid server-side cookie must never
          // claim the user is authenticated.
          clearTelegramCallback();
          setError("ui:connectionFailed");
        }
      })
      .catch(() => {
        if (!mounted) return;
        if (telegramResult === "success") clearTelegramCallback();
        setError("ui:connectionFailed");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, []);

  // Browser tab checks the one-time handshake until Telegram confirms it.
  useEffect(() => {
    if (!linkRequest) return;
    let mounted=true;
    let checking=false;
    const check=async()=>{
      if(checking)return;
      const token=getWebToken();if(!token)return;
      checking=true;
      try {
        const result=await getTelegramAccountLinkStatus(token,linkRequest.challenge);
        if(!mounted)return;
        if(result.linked) {
          setLinkRequest(null);
          const updated=await getWebProfile(token);
          if(mounted) {loadProfile(updated);setNotice('ui:telegramSuccessfullyLinked');}
        } else if(result.status!=="pending") {
          setLinkRequest(null);
          setError('ui:telegramExpired');
        }
      } catch { /* A transient network error does not consume the challenge. */ }
      finally {checking=false;}
    };
    void check();
    const interval=window.setInterval(()=>{void check();},2500);
    return ()=>{mounted=false;window.clearInterval(interval);};
  },[linkRequest]);

  // Privileged website sessions must complete a new TOTP assertion before
  // linking identities. Preserve the backend's MFA enforcement.
  function handleTelegramLinkError(err:unknown, action:"current"|"browser"){
    const detail=err instanceof Error ? err.message : String(err);
    if(detail==="mfa_challenge_required" || detail==="mfa_enrollment_required"){
      setActiveTab("connections");
      setMfaLinkAction(action);
      setMfaLinkSetup(detail==="mfa_enrollment_required");
      setMfaLinkCode("");
      setError("");
      return;
    }
    setError(readableError(err));
  }

  async function linkCurrentTelegram(){
    const token=getWebToken();
    const initData=(await import("@/lib/telegram")).getTelegramWebApp()?.initData;
    if(!token||!initData){setError('ui:telegramOpenBot');return;}
    setBusy(true);setError("");setNotice("");
    try{
      await linkTelegramToWebsite(token,initData);
      loadProfile(await getWebProfile(token));
      setMfaLinkAction(null);
      setNotice('ui:telegramSuccessfullyLinked');
    }catch(e){handleTelegramLinkError(e,"current");}
    finally{setBusy(false);}
  }

  async function verifyMfaAndResumeLink(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const action=mfaLinkAction;
    if(!action||!/^[0-9]{6}$/.test(mfaLinkCode))return;
    setMfaLinkBusy(true);setError("");
    try{
      const verified=await elevateMFA(mfaLinkCode);
      if(!verified.elevated)throw new Error("mfa_challenge_required");
      setMfaLinkAction(null);
      setMfaLinkCode("");
      if(action==="current")await linkCurrentTelegram();
      else await beginTelegramLink();
    }catch(err){
      const detail=err instanceof Error?err.message:String(err);
      if(detail==="invalid_mfa_code")setError('ui:mfaInvalidCode');
      else handleTelegramLinkError(err,action);
    }finally{setMfaLinkBusy(false);}
  }

  async function beginTelegramLink(){
    const token=getWebToken();if(!token)return;
    setLinkBusy(true);setError("");setNotice("");
    try {
      const result=await startTelegramAccountLink(token);
      setLinkRequest({challenge:result.challenge,bot_link:result.bot_link});
      window.open(result.bot_link,"_blank","noopener,noreferrer");
    }catch(e){handleTelegramLinkError(e,"browser");}
    finally{setLinkBusy(false);}
  }

  async function approveBrowserLogin(){
    const initData=getTelegramWebApp()?.initData;
    if(!initData||!telegramProfile||!incomingBrowserLogin||!/^[0-9]{6}$/.test(browserLoginPin)){
      setError("ui:telegramOpenBot");return;
    }
    setLinkBusy(true);setError("");
    try{
      await approveTelegramBrowserLogin(incomingBrowserLogin,initData,browserLoginPin);
      setBrowserLoginApproved(true);
      setBrowserLoginPin("");
      setNotice("");
    }catch(err){setError(readableError(err));}
    finally{setLinkBusy(false);}
  }

  async function approveTelegramLink(){
    const initData=(await import("@/lib/telegram")).getTelegramWebApp()?.initData;
    if(!initData||!incomingLink||!telegramProfile) {
      setError('ui:telegramOpenConfirm');
      return;
    }
    setLinkBusy(true);setError("");
    try {
      const result=await claimTelegramAccountLink(incomingLink,initData);
      if(result.linked){
        setLinkConfirmed(true);
        setNotice('ui:telegramAccountsConnected');
      }
    }catch(e){setError(readableError(e));}
    finally{setLinkBusy(false);}
  }

  function loadProfile(p: WebProfile) {
    setProfile(p);
    storeGuest(p.guest);
    setEmail(p.account.email || "");
    setFirstName(p.account.first_name);
    setLastName(p.account.last_name);
    setPhone(p.account.phone || "");
    setInstagram(p.account.instagram || "");
    setContact(p.account.contact_preference);
    const token = getWebToken();
    if (token) void getWebSessions(token).then(result => setSessionCount(result.sessions.length)).catch(() => setSessionCount(null));
  }

  function readableError(err: unknown): string {
    const raw = err instanceof Error ? err.message : "Error";
    const code = (err as {status?:number})?.status;
    if (raw === "email_already_registered") return "ui:emailUsed";
    if (raw === "invalid_credentials") return "ui:credentials";
    if (code === 429) return "ui:rate";
    if (code === 401) return "ui:authExpired";
    if (code === 422) return "ui:required";
    return raw;
  }

  async function submitAuth(e: FormEvent) {
    e.preventDefault();
    setError(""); setNotice(""); setBusy(true);
    try {
      if (mode==="signup" && !signupCodeSent) {
        // No account is reserved until mailbox control is proved. The same
        // quick-signup OTP is rate-limited and expires after ten minutes.
        await requestQuickSignup(email.trim(),firstName.trim(),signupPrivacyAccepted);
        setSignupCodeSent(true);
        setNotice(language==="cs"
          ?"Pokud lze tento e-mail použít, odeslali jsme osmimístný ověřovací kód."
          :language==="en"?"If this email is eligible, we have sent an 8-digit verification code."
          :language==="ru"?"Если адрес доступен, мы отправили восьмизначный код подтверждения."
          :"Якщо адреса доступна, ми надіслали восьмизначний код підтвердження.");
        return;
      }
      const result = mode === "signup"
        ? await signupWebAccount({
            email: email.trim(), email_code: signupEmailCode.trim(), password,
            first_name: firstName.trim(), last_name: lastName.trim(),
            phone: phone.trim() || null, instagram: instagram.trim() || null,
            contact_preference: contact,
            account_role: accountRole,
            country_code:"CZ",city:"",
            guest_token: getStoredGuestToken(),
            language,
          })
        : await loginWebAccount(email.trim(), password);
      setWebAuth(result);
      loadProfile(result.profile);
      setNotice(mode === "signup" ? "ui:accountCreated" : "ui:welcome");
      setPassword("");
      setSignupEmailCode("");
      setSignupCodeSent(false);
      // Explicit checkbox consent + independently proven website credentials
      // and signed Telegram initData: link during first sign-in to Mini App.
      if (connectOnLogin && getTelegramWebApp()?.initData) {
        const tg=await getVerifiedTelegramSession().catch(()=>null);
        if (tg && !tg.accounts_linked) {
          if (result.profile.email_verified) {
            try {
              await linkTelegramToWebsite(result.token,getTelegramWebApp()!.initData!);
              loadProfile(await getWebProfile(result.token));
              setTelegramProfile({...tg,accounts_linked:true});
              setNotice("ui:telegramSuccessfullyLinked");
            } catch (err) { setError(readableError(err)); return; }
          } else {
            setPendingTelegramConnect(true); setActiveTab("connections"); return;
          }
        }
      }
      const next=takeBooking();
      if(next || screen==="login" || (mode==="signup" && accountRole==="organizer"))window.location.replace(next || (mode==="signup" && accountRole==="organizer"?"/organizer/apply":"/profile"));
    } catch(err) { setError(readableError(err)); }
    finally { setBusy(false); }
  }

  async function submitProfile(e: FormEvent) {
    e.preventDefault();
    const token = getWebToken();
    if (!token) { setError("ui:authExpired"); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await updateWebProfile(token, {
        first_name:firstName.trim(), last_name:lastName.trim(),
        phone:phone.trim()||null, instagram:instagram.trim()||null,
        contact_preference:contact,
        country_code:"CZ",city:"",
      });
      loadProfile(result);
      setNotice("ui:updated");
    } catch(err) { setError(readableError(err)); }
    finally { setBusy(false); }
  }

  async function updatePassword(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const token = getWebToken();
    if (!token) {setError("ui:authExpired");return;}
    if(newPassword.length < 12 || newPassword.length > 128) {
      setError("ui:passwordTooShort");
      return;
    }
    if(newPassword !== confirmPassword) {
      setError("ui:passwordMismatch");
      return;
    }
    setBusy(true);setError("");setNotice("");
    try {
      const auth = await changeWebPassword(token,oldPassword,newPassword);
      setWebAuth(auth);
      loadProfile(auth.profile);
      setOldPassword("");setNewPassword("");setConfirmPassword("");
      setNotice("ui:passwordChanged");
    }catch(err){setError(readableError(err));}
    finally{setBusy(false);}
  }

  async function signOutAllDevices() {
    const token=getWebToken();
    if(!token)return;
    if(!window.confirm(ui.sessionsConfirm))return;
    setBusy(true);setError("");setNotice("");
    try{
      await logoutAllWebSessions(token);
      clearWebAuth();setProfile(null);setSessionCount(null);setMode("login");
      setOldPassword("");setNewPassword("");setConfirmPassword("");
    }catch(err){setError(readableError(err));}
    finally{setBusy(false);}
  }

  async function logOut() {
    setActiveTab("overview");
    const token = getWebToken();
    clearWebAuth(); setProfile(null); setMode("login"); setNotice("");
    if (token) { try { await logoutWebAccount(token); } catch { /* local logout already complete */ } }
    setPassword("");
  }

  const details = (
    <>
      <div className="two-col">
        <label>{tr.first}<input required maxLength={100} autoComplete="given-name" value={firstName} onChange={e=>setFirstName(e.target.value)} /></label>
        <label>{tr.last}<input required maxLength={100} autoComplete="family-name" value={lastName} onChange={e=>setLastName(e.target.value)} /></label>
      </div>
      <label>{tr.phone}<input type="tel" maxLength={40} autoComplete="tel" value={phone} onChange={e=>setPhone(e.target.value)} placeholder="+420 ..." /></label>
      <label>{tr.instagram}<input maxLength={100} value={instagram} onChange={e=>setInstagram(e.target.value)} placeholder="@username" /></label>
      <label>{tr.contact}
        <select value={contact} onChange={e=>setContact(e.target.value as ContactPreference)}>
          <option value="email">Email</option>
          <option value="phone">{tr.phone}</option>
          {contact==="telegram"&&<option value="telegram">{language==="cs"?"Dřívější kontaktní metoda":language==="en"?"Previous contact method":language==="ru"?"Прежний способ связи":"Попередній спосіб зв’язку"}</option>}
          <option value="instagram">Instagram</option>
        </select>
      </label>
    </>
  );

  return (
    <div className="app-shell">
      <AppHeader />
      <main className="page auth-container">
        <Link href="/" className="back-link">{tr.back}</Link>
        {incomingBrowserLogin && telegramProfile && <section className="panel form-stack" aria-label="Approve browser login">
          <h2>{language==="cs"?"Potvrzení přihlášení k webu":language==="en"?"Approve website sign-in":language==="ru"?"Подтвердить вход на сайт":"Підтвердити вхід на сайт"}</h2>
          <p className="form-note">{language==="cs"?"Potvrď pouze přihlášení, které jsi sám/sama zahájil(a) na tickettreat.eu. Cizí žádosti zamítni.":language==="en"?"Only approve if you personally started this sign-in on tickettreat.eu. Never approve an unexpected request.":language==="ru"?"Подтверждай, только если сам начал вход на tickettreat.eu. Чужие запросы не подтверждай.":"Підтверджуй лише власний запит входу на tickettreat.eu."}</p>
          {!browserLoginApproved && <label>
            {language==="cs"?"Šestimístný kód ze stránky tickettreat.eu":language==="en"?"Six-digit code from tickettreat.eu":language==="ru"?"Шестизначный код с сайта":"Шестизначний код із сайту"}
            <input type="text" inputMode="numeric" autoComplete="off"
              pattern="[0-9]{6}" maxLength={6} minLength={6} required
              value={browserLoginPin} onChange={e=>setBrowserLoginPin(e.target.value)}/>
          </label>}
          {browserLoginApproved ? <p role="status">{language==="cs"?"Schváleno. Vrať se do prohlížeče.":language==="en"?"Approved. Return to your browser.":language==="ru"?"Подтверждено. Вернись в браузер.":"Підтверджено. Повернись у браузер."}</p> :
            <button type="button" className="button button-primary"
              disabled={!telegramProfile||linkBusy||!/^[0-9]{6}$/.test(browserLoginPin)} onClick={()=>void approveBrowserLogin()}>
              {linkBusy?"…":language==="cs"?"Potvrdit přihlášení":language==="en"?"Approve sign-in":language==="ru"?"Подтвердить вход":"Підтвердити вхід"}
            </button>}
        </section>}
        {incomingLink && telegramProfile && <section className="panel form-stack" aria-label="Account linking">
          <h2>{ui.confirmTelegram}</h2>
          {linkConfirmed ? <p role="status">{ui.linkConfirmed}</p> : <>
            <p className="form-note">{ui.linkExplain}</p>
            {!telegramProfile && <p className="form-note">{ui.linkInsideBot}</p>}
            <button type="button" className="button button-primary" disabled={!telegramProfile||linkBusy}
              onClick={()=>{void approveTelegramLink();}}>{linkBusy?"…":ui.confirmLink}</button>
          </>}
        </section>}

        {screen==="recovery" ? <>
            {error && <p role="alert">{error.startsWith("ui:")?displayMessage(error):userFacingError(error,language)}</p>}
            {notice && <p role="status">{displayMessage(notice)}</p>}
            <section className="panel form-stack">
              <h3>{ui.passwordRecovery}</h3>
              <p className="form-note">{ui.recoveryHint}</p>
              {mailReady===false&&<p role="alert" className="state-card state-error">{
                ui.mailUnavailable
              }</p>}
              <label>Email<input type="email" required value={email} onChange={e=>setEmail(e.target.value)}/></label>
              <button type="button" className="button button-outline" disabled={busy||mailReady===false||!email.includes("@")} onClick={async()=>{setBusy(true);setError("");try{await requestPasswordReset(email);setNotice("ui:resetSent");}catch(e){setError(readableError(e));}finally{setBusy(false);}}}>
                {ui.sendResetCode}
              </button>
              <form className="form-stack" onSubmit={async(e)=>{e.preventDefault();setBusy(true);setError("");try{await confirmPasswordReset(email,resetCode,resetPassword);setResetCode("");setResetPassword("");setNotice("ui:resetComplete");}catch(err){setError(readableError(err));}finally{setBusy(false);}}}>
                <label>{ui.emailCode}<input required minLength={8} maxLength={8} pattern="[0-9]{8}" autoComplete="one-time-code" name="one-time-code" inputMode="numeric" value={resetCode} onChange={e=>setResetCode(e.target.value)}/></label>
                <label>{ui.newPassword}<input type="password" required minLength={12} maxLength={128} value={resetPassword} onChange={e=>setResetPassword(e.target.value)}/></label>
                <button type="submit" className="button button-primary" disabled={busy}>{ui.resetPassword}</button>
              </form>
            </section>

            <Link href="/login" className="button button-outline">{tr.login}</Link>
          </> : loading ? <div className="state-card">{tr.loading}</div> : profile ? (
          <>
            <ProfilePass profile={profile} language={language}
              roleLabel={profile.account.role === "participant" ? ui.roleParticipant : profile.account.role === "global_admin" ? (language==="ru"?"Главный администратор":language==="cs"?"Hlavní administrátor":language==="uk"?"Головний адміністратор":"Global administrator") : ui.roleOrganizer}/>
            <div role="tablist" aria-label={tr.profile} className="tt-ph-tabs">
              {profileTabs.map((tab, index) => (
                <button key={tab} type="button" role="tab" id={`profile-tab-${tab}`}
                  aria-selected={activeTab === tab} aria-controls={`profile-panel-${tab}`}
                  tabIndex={activeTab === tab ? 0 : -1}
                  className={activeTab === tab ? "button button-primary" : "button button-outline"}
                  onClick={() => setActiveTab(tab)}
                  onKeyDown={event => {
                    let next = index;
                    switch (event.key) {
                      case "ArrowRight": next = (index + 1) % profileTabs.length; break;
                      case "ArrowLeft": next = (index + profileTabs.length - 1) % profileTabs.length; break;
                      case "Home": next = 0; break;
                      case "End": next = profileTabs.length - 1; break;
                      default: return;
                    }
                    event.preventDefault();
                    setActiveTab(profileTabs[next]);
                    document.getElementById(`profile-tab-${profileTabs[next]}`)?.focus();
                  }}>{profileTabLabels[language][tab]}</button>
              ))}
            </div>
            {error && <div className="state-card state-error" role="alert">{error.startsWith("ui:")?displayMessage(error):userFacingError(error,language)}</div>}
            {notice && <div className="success-banner" role="status">{displayMessage(notice)}</div>}
            <div id="profile-panel-overview" role="tabpanel" aria-labelledby="profile-tab-overview" hidden={activeTab !== "overview"}>
              {activeTab === "overview" && <ProfileHome profile={profile} language={language}/>}
              <div className="tt-ph-links">
                <Link href="/tickets" className="button button-outline">{tr.tickets}</Link>
                {profile.account.role !== "participant" && <Link href="/admin" className="button button-primary">{ui.organizerDashboard}</Link>}
                <Link href="/admin/team" className="button button-outline">{language==="cs"?"Tým pořadatele":language==="ru"?"Команда организатора":language==="uk"?"Команда організатора":"Organizer team"}</Link>
                {profile.account.role==="participant"&&<Link href="/organizer/apply" className="button button-outline">{ui.becomeOrganizer}</Link>}
              </div>
              <CheckInAccessCard />
            </div>
            <div id="profile-panel-achievements" role="tabpanel" aria-labelledby="profile-tab-achievements" hidden={activeTab !== "achievements"}>
              {activeTab === "achievements" && <ProfileAwards/>}
            </div>
            <div id="profile-panel-broadcasts" role="tabpanel" aria-labelledby="profile-tab-broadcasts" hidden={activeTab !== "broadcasts"}>
              {activeTab === "broadcasts" && <BroadcastPreferences/>}
            </div>
            <div id="profile-panel-details" role="tabpanel" aria-labelledby="profile-tab-details" hidden={activeTab !== "details"}>
            <form className="panel form-stack" onSubmit={submitProfile}>
              <h2>{tr.profile}</h2>
              <label>{tr.email}<input type="email" autoComplete="email" value={email} disabled readOnly /></label>
              {details}
              <button type="submit" className="button button-primary" disabled={busy}>{busy ? tr.saving : tr.save}</button>
            </form>
            </div>
            <div id="profile-panel-connections" role="tabpanel" aria-labelledby="profile-tab-connections" hidden={activeTab !== "connections"}>
              {telegramMigration&&profile.account.role==="global_admin"&&<section className="panel form-stack" aria-label="Private administrator Telegram alerts">
                <h3>{language==="cs"?"Interní upozornění správce":"Private administrator alerts"}</h3>
                <p className="form-note">{language==="cs"?"Pro interní upozornění ověřte svůj vlastní účet Telegram. Je nutný ověřený e-mail a vícefaktorové ověření. Veřejný bot zůstává uzavřen.":"Verify your own Telegram account for private administrative alerts. A verified email and multifactor authentication are required. The public bot remains closed."}</p>
                {profile.email_verified?<TelegramSignIn link migration />:<p className="form-note">{ui.verifyEmailHelp}</p>}
                <Link href="/security/mfa" className="button button-outline">{ui.mfaManage}</Link>
              </section>}
              {profile.email_verified && !profile.guest.telegram_id && telegramProfile && <section className="panel form-stack">
                <h3>{ui.telegramTitle}</h3>
                {profile.guest.telegram_id ? <p className="form-note">✓ {ui.telegramLinked}</p> : <>
                  <p className="form-note">{ui.telegramNotLinked}</p>
                  {telegramProfile && <button className="button button-outline" type="button" disabled={busy||mfaLinkBusy}
                    onClick={()=>{void linkCurrentTelegram();}}>{ui.linkCurrent}</button>}
                  <button className="button button-primary" type="button" disabled={linkBusy}
                    onClick={()=>{void beginTelegramLink();}}>
                    {linkBusy?"…":ui.linkViaBot}
                  </button>
                  {linkRequest && <div className="form-stack">
                    <p className="form-note">{ui.linkWaiting}</p>
                    <a className="button button-outline" href={linkRequest.bot_link} target="_blank" rel="noopener noreferrer">{language==="cs"?"Potvrdit propojení":"Confirm connection"}</a>
                  </div>}
                </>}
              </section>}
              {mfaLinkAction && <section className="panel form-stack" aria-label="Confirm account security">
                <h3>{ui.securityConfirmation}</h3>
                <p className="form-note">{ui.mfaExplanation}</p>
                {mfaLinkSetup ? <>
                  <p className="form-note">{ui.mfaSetupFirst}</p>
                  <Link href="/security/mfa" className="button button-outline">{ui.mfaSetup}</Link>
                </> : <form className="form-stack" onSubmit={e=>{void verifyMfaAndResumeLink(e);}}>
                  <label>{ui.mfaCode}
                    <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required
                      value={mfaLinkCode} onChange={e=>setMfaLinkCode(e.target.value)}/>
                  </label>
                  <button type="submit" className="button button-primary" disabled={mfaLinkBusy||mfaLinkCode.length!==6}>{mfaLinkBusy?"…":ui.mfaVerifyLink}</button>
                  <Link href="/security/mfa" className="button button-outline">{ui.mfaManage}</Link>
                </form>}
              </section>}
              {!profile.email_verified && profile.account.email && <div className="panel form-stack">
                <h3>{ui.verifyEmailTitle}</h3>
                <p className="form-note">{ui.verifyEmailHelp}</p>
                <button type="button" className="button button-outline" disabled={busy||mailReady===false}
                  onClick={async()=>{const token=getWebToken();if(!token)return;setBusy(true);setError("");try{await requestEmailVerification(token);setNotice("ui:verificationSent");}catch(e){setError(readableError(e));}finally{setBusy(false);}}}>
                  {ui.sendCode}</button>
                <form className="form-stack" onSubmit={async(e)=>{e.preventDefault();const token=getWebToken();if(!token)return;setBusy(true);setError("");try{if(!profile.account.email)return;await confirmAccountEmail(token,profile.account.email,verificationCode);loadProfile(await getWebProfile(token));setVerificationCode("");setNotice("ui:emailVerifiedNotice");if(pendingTelegramConnect&&getTelegramWebApp()?.initData){try{await linkTelegramToWebsite(token,getTelegramWebApp()!.initData!);loadProfile(await getWebProfile(token));setTelegramProfile(tg=>tg?{...tg,accounts_linked:true}:tg);setPendingTelegramConnect(false);setNotice("ui:telegramSuccessfullyLinked");}catch(linkErr){setError(readableError(linkErr));}}}catch(err){setError(readableError(err));}finally{setBusy(false);}}}>
                  <label>{ui.emailCode}<input type="text" autoComplete="one-time-code" name="one-time-code" inputMode="numeric" pattern="[0-9]{8}" required minLength={8} maxLength={8} value={verificationCode} onChange={e=>setVerificationCode(e.target.value)}/></label>
                  <button type="submit" className="button button-primary" disabled={busy}>{ui.confirmEmail}</button>
                </form>
              </div>}
              {!profile.account.email && <section className="panel form-stack" aria-label="Add account email">
                <h3>{language==="cs"?"Přidat e-mail (volitelné)":"Add an email (optional)"}</h3>
                <p className="form-note">{language==="cs"?"Vstupenky už patří k tomuto účtu. E-mail slouží k přihlášení, obnově účtu a upozorněním.":"Your tickets already belong to this account. Email can be used for sign-in, recovery and notifications."}</p>
                <label>{tr.email}<input type="email" required maxLength={255} autoComplete="email"
                  value={newTelegramEmail} onChange={e=>{setNewTelegramEmail(e.target.value);setEmailAttachSent(false);}}/></label>
                <button type="button" className="button button-outline" disabled={busy||mailReady===false||!newTelegramEmail.includes("@")}
                  onClick={async()=>{const token=getWebToken();if(!token)return;setBusy(true);setError("");try{await requestTelegramEmailAttach(token,newTelegramEmail.trim());setEmailAttachSent(true);setNotice("ui:verificationSent");}catch(err){setError(err instanceof Error&&err.message==="email_already_registered_link_accounts"?(language==="cs"?"E-mail již patří jinému účtu. Přihlas se k němu nebo kontaktuj podporu.":"This email belongs to another account. Sign in there or contact support."):readableError(err));}finally{setBusy(false);}}}>
                  {ui.sendCode}
                </button>
                {emailAttachSent && <form className="form-stack" onSubmit={async(e)=>{e.preventDefault();const token=getWebToken();if(!token)return;setBusy(true);setError("");try{await confirmTelegramEmailAttach(token,newTelegramEmail.trim(),newTelegramEmailCode);loadProfile(await getWebProfile(token));setNewTelegramEmailCode("");setEmailAttachSent(false);setNotice("ui:emailVerifiedNotice");}catch(err){setError(readableError(err));}finally{setBusy(false);}}}>
                  <label>{ui.emailCode}<input type="text" inputMode="numeric" autoComplete="one-time-code"
                    pattern="[0-9]{8}" minLength={8} maxLength={8} required
                    value={newTelegramEmailCode} onChange={e=>setNewTelegramEmailCode(e.target.value)}/></label>
                  <button type="submit" className="button button-primary" disabled={busy}>{ui.confirmEmail}</button>
                </form>}
              </section>}
              {profile.email_verified&&<p className="form-note">✓ {ui.emailVerified}</p>}
              <div className="panel form-stack">
              <GoogleSignIn link />
              <FacebookSignIn link linked={profile.facebook_linked} />
              <p className="form-note">{ui.googlePasswordHint}</p>
              </div>
            </div>
            <div id="profile-panel-security" role="tabpanel" aria-labelledby="profile-tab-security" hidden={activeTab !== "security"}>
            <section className="panel form-stack">
              <h2>{ui.accountSecurity}</h2>
              <p className="form-note">{ui.passwordWarning}</p>
              {profile.account.email && <form className="form-stack" onSubmit={updatePassword}>
                <label>{ui.currentPassword}
                  <input required type="password" autoComplete="current-password" value={oldPassword}
                    onChange={e=>setOldPassword(e.target.value)}/></label>
                <label>{ui.newPassword}
                  <input required type="password" autoComplete="new-password" minLength={12} maxLength={128}
                    value={newPassword} onChange={e=>setNewPassword(e.target.value)}/></label>
                <label>{ui.confirmPassword}
                  <input required type="password" autoComplete="new-password" minLength={12} maxLength={128}
                    value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)}/></label>
                <button type="submit" className="button button-primary" disabled={busy}>
                  {ui.changePassword}</button>
              </form>}
              <Link href="/security/mfa" className="button button-outline">{ui.twoFactor}</Link>
              {profile.account.role==="organizer"&&<div className="panel form-stack" style={{marginTop:12}}>
                <h3>{language==="cs"?"Další ověřovací zařízení":language==="en"?"Additional authenticator":language==="ru"?"Дополнительный аутентификатор":"Додатковий автентифікатор"}</h3>
                <p className="form-note">{language==="cs"?"Chcete připojit druhý telefon? V nastavení 2FA nejprve potvrďte aktuální kód, pak přidejte nové zařízení a ověřte jeho vlastní kód.":language==="en"?"Want to connect another phone? Verify your current 2FA code, then add the new device and confirm its own code.":language==="ru"?"Чтобы подключить второй телефон, подтверди действующий 2FA-код, затем добавь устройство и проверь код с него.":"Щоб підключити другий телефон, підтвердьте поточний код 2FA, додайте пристрій і перевірте код із нього."}</p>
                <Link href="/security/mfa#authenticator-devices" className="button button-primary">
                  {language==="cs"?"Spravovat zařízení 2FA":language==="en"?"Manage 2FA devices":language==="ru"?"Управлять устройствами 2FA":"Керувати пристроями 2FA"}
                </Link>
              </div>}
              <Link href="/privacy" className="button button-outline">
                {language==="ru"?"Мои данные и запрос на удаление":language==="uk"?"Мої дані та запит на видалення":language==="cs"?"Moje údaje a žádost o výmaz":"My data and erasure request"}
              </Link>
              <div className="security-session-row">
                <p>{ui.activeSessions}: <strong>{sessionCount ?? "-"}</strong></p>
                <button type="button" className="button button-outline" onClick={signOutAllDevices}
                  disabled={busy}>{ui.signOutEverywhere}</button>
              </div>
            </section>
            </div>
            <div className="profile-actions"><button type="button" className="button button-outline" onClick={logOut}>{tr.logout}</button></div>
          </>
        ) : (
          <>
            <LoginArt language={language}/>
            <h1>{screen==="login" ? (mode==="signup" ? tr.signup : tr.login) : tr.title}</h1>
            {telegramProfile && <section className="panel telegram-verified-profile">
              <span className="status status-success">✓ {ui.telegramVerified}</span>
              <h2>{telegramProfile.telegram.first_name}</h2>
              <p>{ui.telegramSignedIn}</p>
              <div className="tt-telegram-tickets-action">
                <Link href="/tickets" className="button button-outline">{tr.tickets}</Link>
              </div>
              <small className="tt-telegram-separate-note">{ui.telegramSeparate}</small>
            </section>}
            {telegramMigration&&<section className="panel form-stack" aria-label="Existing Telegram account recovery">
              <h2>{language==="cs"?"Převod stávajícího účtu":"Recover an existing account"}</h2>
              <p>{language==="cs"?"Veřejný bot skončil. Ověřte svůj původní účet a přidejte e-mail, abyste nepřišli o vstupenky. Nevytvářejte nový účet.":"The public bot has closed. Verify your existing account and add an email to keep your tickets. Do not create a new account."}</p>
              <TelegramSignIn migration />
              <Link href="/support" className="button button-outline">{language==="cs"?"Kontaktovat podporu":"Contact support"}</Link>
            </section>}
            <p className="form-note">{telegramProfile
              ? language==="cs"?"Účet TicketTreat už máš. Níže se přihlas jen pro propojení jiného stávajícího účtu."
              :language==="en"?"Your TicketTreat account already exists. Sign in below only to connect another existing account."
              :language==="ru"?"Ты уже вошёл в TicketTreat. Войди ниже только для связи другого аккаунта."
              :"Твій обліковий запис TicketTreat уже існує. Увійди нижче лише для зв’язку іншого акаунта."
              :tr.need}</p>
            <div className={telegramProfile?"auth-tabs auth-tabs--single":"auth-tabs"} role="tablist">
              {!telegramProfile && <button type="button" className={mode==="signup"?"active":""} onClick={()=>{setMode("signup");setError("");setSignupCodeSent(false);setSignupEmailCode("");}}>{tr.signup}</button>}
              <button type="button" className={mode==="login"?"active":""} onClick={()=>{setMode("login");setError("");setSignupCodeSent(false);setSignupEmailCode("");}}>{tr.login}</button>
            </div>
            {error && <div className="state-card state-error" role="alert">{error.startsWith("ui:")?displayMessage(error):userFacingError(error,language)}</div>}
            {notice && <div className="success-banner" role="status">{displayMessage(notice)}</div>}
            <form className="panel form-stack" onSubmit={submitAuth}>
              <h2>{mode==="signup"
                ?language==="cs"?"Registrace e-mailem"
                :language==="en"?"Create an account with email"
                :language==="ru"?"Регистрация по email"
                :"Реєстрація через email"
                :language==="cs"?"Přihlášení":language==="en"?"Sign in":tr.login}</h2>
              {!telegramProfile && <div className="tt-auth-social-row" role="group"
                aria-label={language==="cs"?"Přihlášení přes služby":language==="en"?"Sign in with a provider":language==="ru"?"Вход через сервис": "Вхід через сервіс"}>
                <GoogleSignIn compact />
                <FacebookSignIn compact />
              </div>}
              <div className="tt-auth-method-divider" aria-hidden="true"><span>
                {language==="cs"?"nebo e-mailem":language==="en"?"or with email":language==="ru"?"или через email":"або через email"}
              </span></div>
              {telegramProfile && !telegramProfile.accounts_linked && mode==="login" && <label className="form-note">
                <input type="checkbox" checked={connectOnLogin} onChange={e=>setConnectOnLogin(e.target.checked)}/>
                {" "}{language==="cs"?"Po přihlášení propojit tento ověřený účet s mým stávajícím TicketTreat účtem.":language==="en"?"After signing in, connect this verified account to my existing TicketTreat account.":language==="ru"?"После входа связать этот подтверждённый аккаунт с моим существующим аккаунтом TicketTreat.":"Після входу з’єднати цей підтверджений акаунт із моїм акаунтом TicketTreat."}
              </label>}
              {mode==="signup" && (
                <fieldset className="event-language-fieldset">
                  <legend>{language==="en"?"Register as":language==="cs"?"Typ účtu":language==="uk"?"Зареєструватися як":"Зарегистрироваться как"}</legend>
                  <div className="role-options">
                    <label><input type="radio" name="account_role" value="participant" checked={accountRole==="participant"} onChange={()=>setAccountRole("participant")} />
                      {language==="en"?"Event participant":language==="cs"?"Účastník akcí":language==="uk"?"Учасник подій":"Участник ивентов"}</label>
                    <label><input type="radio" name="account_role" value="organizer" checked={accountRole==="organizer"} onChange={()=>setAccountRole("organizer")} />
                      {language==="en"?"Event organizer":language==="cs"?"Pořadatel":language==="uk"?"Організатор подій":"Организатор ивентов"}</label>
                  </div>
                  {accountRole==="organizer"&&<p className="form-note">{language==="cs"?"Po registraci vyplníte krátkou žádost pořadatele.":"After registration, you will complete a short organizer application."}</p>}
                </fieldset>
              )}
              {mode==="signup" && details}
              <label>{tr.email}<input type="email" required maxLength={255} autoComplete="email" value={email} onChange={e=>{setEmail(e.target.value);setSignupCodeSent(false);setSignupEmailCode("");}} /></label>
              {mode==="signup" && signupCodeSent && <label>
                {language==="cs"?"Ověřovací kód z e-mailu":language==="en"?"Email verification code":language==="ru"?"Код подтверждения email":"Код підтвердження email"}
                <input type="text" inputMode="numeric" pattern="[0-9]{8}" minLength={8} maxLength={8}
                  autoComplete="one-time-code" required value={signupEmailCode}
                  onChange={e=>setSignupEmailCode(e.target.value.replace(/[^0-9]/g,"").slice(0,8))}
                  aria-label={language==="cs"?"Osmimístný ověřovací kód":language==="en"?"8-digit email verification code":language==="ru"?"Восьмизначный код email":"Восьмизначний код email"} />
              </label>}
              <label>{mode==="signup"?tr.password:language==="cs"?"Heslo":language==="en"?"Password":language==="ru"?"Пароль":"Пароль"}<input type="password" required minLength={mode==="signup"?12:1} maxLength={128} autoComplete={mode==="signup"?"new-password":"current-password"} value={password} onChange={e=>setPassword(e.target.value)} /></label>
              {mode==="signup" && <label className="form-note">
                <input type="checkbox" checked={signupPrivacyAccepted} required
                  aria-label={language==="cs"?"Souhlasím s podmínkami registrace":language==="en"?"I accept registration terms":language==="ru"?"Я согласен с условиями регистрации":"Я погоджуюся з умовами реєстрації"}
                  onChange={e=>setSignupPrivacyAccepted(e.target.checked)} />
                {" "}{language==="cs"?"Souhlasím s podmínkami používání a beru na vědomí zásady ochrany osobních údajů.":language==="en"?"I accept the Terms of Service and acknowledge the Privacy Policy.":language==="ru"?"Я принимаю условия использования и ознакомился с политикой конфиденциальности.":"Я приймаю умови користування та ознайомився з політикою конфіденційності."}
              </label>}
              {mode==="signup" && <p className="tt-legal-at-collection">
                {language==="ru"?"Перед регистрацией ознакомься с ":language==="uk"?"Перед реєстрацією ознайомся з ":language==="cs"?"Před registrací si přečti ":"Before creating an account, read the "}
                <Link href="/privacy-policy" target="_blank" rel="noopener noreferrer">{language==="ru"?"политикой конфиденциальности":language==="uk"?"політикою конфіденційності":language==="cs"?"zásady ochrany osobních údajů":"Privacy Policy"}</Link>
                {" "}{language==="ru"?"и ":language==="uk"?"та ":language==="cs"?"a ":"and "}
                <Link href="/terms" target="_blank" rel="noopener noreferrer">{language==="ru"?"условиями использования":language==="uk"?"умовами користування":language==="cs"?"obchodní podmínky":"Terms of Service"}</Link>.
                {" "}{language==="ru"?"Создание аккаунта не означает согласия на маркетинговые рассылки.":language==="uk"?"Створення акаунта не означає згоди на маркетингові розсилки.":language==="cs"?"Registrace neznamená souhlas s marketingovým zasíláním.":"Creating an account does not consent to marketing."}
              </p>}
              {mode==="signup"&&<p className="form-note">{tr.passwordHint}</p>}
              <button className="button button-primary" type="submit" disabled={busy}>{busy?tr.loading:mode==="signup" && signupCodeSent
                ?(language==="cs"?"Ověřit e-mail a vytvořit účet":language==="en"?"Verify email and create account":language==="ru"?"Подтвердить email и создать аккаунт":"Підтвердити email і створити акаунт")
                :mode==="signup"
                  ?(language==="cs"?"Odeslat ověřovací kód":language==="en"?"Send verification code":language==="ru"?"Отправить код подтверждения":"Надіслати код підтвердження")
                  :tr.login}</button>
              {mode==="signup" && signupCodeSent && <button className="button button-outline" type="button" disabled={busy}
                onClick={async()=>{
                  setBusy(true);setError("");setNotice("");
                  try {
                    await requestQuickSignup(email.trim(),firstName.trim(),signupPrivacyAccepted);
                    setNotice(language==="cs"?"Pokud lze e-mail použít, byl odeslán nový kód.":language==="en"?"If eligible, a new verification code was sent.":language==="ru"?"Если адрес доступен, отправлен новый код.":"Якщо адреса доступна, надіслано новий код.");
                    setSignupEmailCode("");
                  } catch(err) { setError(readableError(err)); }
                  finally { setBusy(false); }
                }}>
                {language==="cs"?"Poslat kód znovu":language==="en"?"Resend code":language==="ru"?"Отправить код ещё раз":"Надіслати код повторно"}
              </button>}
            </form>
            <Link href="/password-recovery" className="button button-outline">
              {language==="ru"?"Забыли пароль?":language==="uk"?"Забули пароль?":language==="cs"?"Zapomenuté heslo?":"Forgot password?"}
            </Link>
          </>
        )}
      </main>
    </div>
  );
}
