# TicketTreat — smlouva s pořadatelem o využívání platformy a platbách (NÁVRH)

**Nezveřejňovat ani nepřijímat elektronicky před schválením obou stran a českým právníkem.** Dosud neobsahuje ověřené údaje provozovatele ani přehled vyžadovaných regulatorních souhlasů.

### Smluvní strany

- Provozovatel TicketTreat: [NÁZEV / OSVČ], IČO [DOPLNIT], sídlo [DOPLNIT], kontaktní e-mail [DOPLNIT] (dále „Platforma“).
- Pořadatel: [NÁZEV], IČO [DOPLNIT], DIČ [POKUD PŘIDĚLENO], sídlo [DOPLNIT], e-mail [DOPLNIT] (dále „Pořadatel“).

### Předmět a role

Platforma poskytuje software pro nabídku akcí, správu rezervací, vstupenek a datových přehledů. Pořadatel je vůči kupujícímu prodávajícím a zpravidla „merchant of record“ pro přímou platbu, pokud tuto roli umožňuje aktuální nastavení Stripe a smlouvy stran. Pořadatel odpovídá za oprávnění k podnikání, bezpečnost a realizaci akce, cenu, spotřebitelská práva, reklamace, licence a daňové povinnosti.

### Stripe Connect a peněžní toky

Pořadatel se připojí vlastním Stripe Connect účtem, podstoupí KYC a zajišťuje vlastní pravdivé údaje o skutečných majitelích a bankovním účtu. Platby zákazníků jsou v pilotní verzi **Direct Charges** na jeho Stripe účet. Platforma je nepřijímá do svého zůstatku a neprovádí převody za pořadatele. Základní provize Platformy v této pilotní verzi činí **0 %**; změna sazby vyžaduje novou prokazatelně přijatou smluvní verzi. Poplatky Stripe, refundace, chargebacky, případná záporná salda a výplaty se řídí podmínkami Stripe a skutečnou konfigurací Connect, kterou je nutné smluvně ověřit [SCHVÁLIT ODPOVĚDNOST].

### Objednávky a QR

Pořadatel nesmí sám označit objednávku za uhrazenou. Platforma vydá vstupenku až po ověřeném potvrzení Stripe a kontrole kapacity. Při pozdní nebo problematické platbě se objednávka dá k ručnímu přezkumu; automatické vydání QR nemusí být možné. Pořadatel zajistí vyřešení a informování zákazníka.

### Refundace a spory

Pořadatel rozhoduje o oprávněných žádostech zákazníků a vykoná refundace ve Stripe v mezích svých oprávnění. Platforma odráží ověřené výsledky. Při sporu o platbu může dočasně zneplatnit vstupenku, aniž by tím označila platbu za vrácenou. Povinnost plnit zákonné nároky spotřebitele nelze přenést pouze na Stripe ani vyloučit smlouvou.

### Finance a doklady

Platforma poskytuje evidenci potvrzených událostí, podklady pro účetní, náklady zadané pořadatelem, výpisy Stripe a PDF potvrzení o platbě/refundaci. Výpis odeslaný Stripe není důkazem připsání na bankovní účet. Nahraný náklad není automaticky uznatelným daňovým výdajem. Uvedené technické dokumenty nejsou daňovými doklady.

Vystavování faktur a opravných daňových dokladů musí předcházet ověření vydavatele, DPH a příslušných údajů o plnění, odběrateli a datu zdanitelného plnění. Pokud bude Platforma vydávat daňové doklady jménem Pořadatele, musí existovat výslovné smluvní zmocnění a proces zachovávající důkazní hodnotu originálu; před implementací se konzultuje § 28 až § 35 zákona č. 235/2004 Sb.

### Data, zabezpečení a archivace

Pořadatel používá MFA pro přístup k citlivé finanční evidenci. Strany společně doplní přílohu GDPR/DPA podle skutečných rolí, retenční lhůty, práva kupujících a postup při incidentu. Daňové doklady, pokud se vystavují, se uchovávají s přístupností a integritou po zákonnou dobu.

### Trvání, ukončení a odpovědnost

Pořadatel nesmí přes Platformu nabízet zakázané nebo protiprávní akce. Ukončení spolupráce nesmaže závazky k již zakoupeným vstupenkám a zákonné účetní záznamy. Rozsah záruk, limity odpovědnosti, jurisdikce a oznámení změn [DOPLNÍ PRÁVNÍK].

### Elektronický souhlas

Po schválení verze lze přijetí evidovat přihlášeným statutárním zástupcem Pořadatele s MFA a kryptografickým otiskem textu. Toto potvrzení **není kvalifikovaným elektronickým podpisem**; právník musí posoudit dostatečnost zvoleného způsobu pro konkrétní smlouvu.

**Kontrolní seznam:** ověřit všechny IČO a jednatelská oprávnění, skutečné Stripe role, poplatky/chargeback liability, reklamační řád, GDPR přílohu, dobu archivace, možnost elektronického přijetí a znění před zveřejněním.

Právní podklad: [zákon o DPH č. 235/2004 Sb.](https://e-sbirka.gov.cz/sb/2004/235), zejména pravidla dokladů a uchovávání.
