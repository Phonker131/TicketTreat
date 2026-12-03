# GDPR — interní provozní registr a postupy (návrh, 3. 12. 2026)
Nejde o potvrzení souladu. Vyplnit identitu správce, zodpovědné osoby, kontakty, skutečné systémy a důkazy mimo veřejný repozitář. Před aktivací plateb schválit přílohu A smlouvy, informační povinnosti a skutečnou retenci.
## 1. Záznamy dle čl. 30 GDPR — výchozí mapa
| Operace | Role / účel | Kategorie a právní základ | Příjemci / evidence |
|---|---|---|---|
| Účet a autentizace | Platforma správce; vytvoření účtu, přihlášení | Jméno, e-mail, ID, ověření; čl. 6(1)(b), bezpečnost (f) | Hosting; Google/Meta/Telegram podle volby, ověřit role |
| Rezervace a check-in | Pořadatel správce; Platforma dle skutečného účelu správce nebo zpracovatel | ID, jméno, kontakt, QR, účast; smlouva (b), pokyny čl. 28 | Pouze příslušný pořadatel a oprávněné osoby |
| Stripe Direct Charges | Samostatné účely Platformy, prodávajícího a Stripe; role ověřit | ID objednávky/transakce, částka, měna, stav, refundace/spor; (b), (c) dle konkrétní povinnosti, (f) prevence podvodů | Stripe, prodávající; žádné plné PAN/CVC nebo bankovní přihlašovací údaje |
| Podpora a reklamace | Správce odpovědné služby | Kontakt, obsah případu; (b), (c) nebo (f) dle účelu | Oprávněná podpora, prodávající v nutném rozsahu, Resend |
| Bezpečnost a audit | Platforma správce | Relace, pokusy, omezené identifikátory, audit; (f), případně (c) | Omezený bezpečnostní tým; LIA |
| Marketing | Správce konkrétního marketingu | Kontakt, preference, důkaz souhlasu; (a), oddělené posouzení § 7 zákona 480/2004 | Resend/Telegram; bez exportu všem pořadatelům |
| Cookies/mapy | Platforma správce dle skutečného účelu | Technické údaje a volba; nezbytnost / (a) u volitelného | Google Maps pouze po souhlasu; Stripe ověřit checkout |
| GDPR žádosti | Odpovědný správce | Kontakt, ověření, žádost a rozhodnutí; (c) | Omezený tým, případně ÚOOÚ |
Doplnit subjekty údajů, skutečnou právní povinnost, země, předání, lhůty, opatření, správce/zpracovatele a společné správce. Role nelze určit pouze podle smluvního označení. Čl. 30 výjimka pro malé podniky není automatická při pravidelném zpracování.
## 2. Návrh retence — hodnoty k výslovnému schválení, ne tvrzení o aktuální konfiguraci
- Aktivní účet: po dobu služby; neaktivita 24 měsíců jako kandidát pro přezkum a upozornění, ne automatické mazání finanční historie.
- Bezplatné akce/check-in: návrh 90 dnů po skončení, následně anonymizovat nebo odstranit, pokud není konkrétní právní důvod; návštěvnost jen skutečně anonymní. Ověřit legacy Telegram a čekací listiny.
- Běžné provozní logy: 30 dnů; bezpečnostní audit 180 dnů jako návrh, individuální incidentní hold s odůvodněním a termínem revize.
- Doručovací metadata: 90 dnů; uzavřená běžná podpora 12 měsíců, spory a zákonné evidence odděleně. Důkaz souhlasu/odvolání uchovat dle vyhodnocení právních nároků; minimální suppression záznam tak dlouho, jak je nutné k respektování zákazu dalšího marketingu.
- Placené objednávky: oddělit účastnická data od nezbytné finanční evidence. Pro běžné nároky posoudit české promlčení, přerušení a právní hold; nikoli uchovávat všechna data bez výběru. Účetní a daňové doklady dle konkrétní povinnosti, viz účetní protokol.
- Zálohy: cílový cyklus 30 dnů pro běžná data pouze po ověření dostupnosti a obnovy. Obnova nesmí obnovit vymazané účty bez re-aplikace výmazů. Zákonná archivace je odlišná od záloh.
Vlastník schválí pro každý údaj rozsah, lhůtu, automatizaci, výjimky, revizi a důkaz výmazu. Nevynucovat navržené hodnoty v production bez bezpečné migrace.
## 3. Dodavatelé a předání
Kandidáti dle kódu: Railway (hosting/DB), Resend (e-mail), Stripe (platby), Google (login/mapy), Meta (login), Telegram (bot/Mini App). Pro každého zapsat právní entitu, skutečnou roli a účely, smlouvu/DPA, seznam dalších zpracovatelů, region uložení a vzdáleného přístupu, SCC/rozhodnutí o odpovídající ochraně a případný TIA. Nepředpokládat EU region ani certifikaci bez dokladu. Pokud poskytovatel jedná jako správce, informovat uživatele o jeho roli; nezaměňovat jeho podmínky za čl. 28.
## 4. Žádosti a incidenty
Přijímat i bez přihlášení na ověřený privacy kontakt; ověřovat totožnost přiměřeně, nekopírovat průkaz rutinně. Evidovat přijetí, rozsah, termín, odpovědnou osobu, rozhodnutí a odpověď. Do jednoho měsíce, případné prodloužení o dva měsíce oznámit v prvním měsíci s důvody. Posoudit práva podle okolností; odmítnutí zdůvodnit a poučit o stížnosti. Výmaz s finančními/legacy blokery ručně přezkoumat, nesmazat povinný doklad, omezit nepotřebné údaje. Předat žádost relevantnímu správci bezpečně, neprozrazovat jiné osoby.
Incident: omezit přístup, uchovat důkazy bezpečně, určit okamžik zjištění, povahu, subjekty, dopady a opatření, rozhodnout o riziku. Zpracovatel informuje správce bez zbytečného odkladu. Správce hlásí ÚOOÚ do 72 hodin od zjištění, pokud není nepravděpodobné riziko; při vysokém riziku informuje subjekty bez zbytečného odkladu dle čl. 34 a výjimek. Evidovat i nehlášené incidenty a důvody. Nezveřejňovat identifikátory a tajemství.
## 5. LIA/DPIA a ověřovací důkazy
LIA pro každý legitimní zájem: účel, nezbytnost, alternativy, očekávání a rizika, minimalizace, námitky, schválení. DPIA screening před novým rizikovým zpracováním (profilování, děti, citlivé akce, rozsáhlé monitorování, automatické rozhodování), DPIA dle čl. 35 při vysokém riziku; případně předchozí konzultace čl. 36. Ověřit funkce loyalty, blokací a platebních rizik podle skutečného dopadu, ne tvrdit bez důkazů absenci automatických rozhodnutí. Změny evidovat a revidovat nejméně ročně nebo před novou funkcí.
Zdroje: https://eur-lex.europa.eu/eli/reg/2016/679/oj ; https://uoou.gov.cz/ .
