# TicketTreat — smlouva s pořadatelem o využívání platformy a platbách (NÁVRH)

**Nezveřejňovat ani nepřijímat elektronicky před schválením obou stran a českým právníkem.** Dosud neobsahuje ověřené údaje provozovatele ani přehled vyžadovaných regulatorních souhlasů.

### Smluvní strany

- Provozovatel TicketTreat: [NÁZEV / OSVČ], IČO [DOPLNIT], sídlo [DOPLNIT], kontaktní e-mail [DOPLNIT] (dále „Platforma“).
- Pořadatel: [NÁZEV], IČO [DOPLNIT], DIČ [POKUD PŘIDĚLENO], sídlo [DOPLNIT], e-mail [DOPLNIT] (dále „Pořadatel“).

### Předmět a role

Platforma poskytuje software pro nabídku akcí, správu rezervací, vstupenek a datových přehledů. Pořadatel je jediným prodávajícím vůči kupujícímu a příjemcem přímé platby (merchant of record); placený prodej je povolen jen při ověření této role. Platforma není pořadatelem, spolupořadatelem, prodávajícím vstupenek, ručitelem ani poskytovatelem platebních služeb a nepřebírá dluhy Pořadatele. Pořadatel odpovídá za oprávnění k podnikání, bezpečnost a realizaci akce, cenu, spotřebitelská práva, reklamace, licence a daňové povinnosti.

### Stripe Connect a peněžní toky

Pořadatel se připojí vlastním Stripe Connect účtem, podstoupí KYC a zajišťuje vlastní pravdivé údaje o skutečných majitelích a bankovním účtu. Platby zákazníků jsou v pilotní verzi **Direct Charges** na jeho Stripe účet. Platforma je nepřijímá do svého zůstatku a neprovádí převody za pořadatele. Základní provize Platformy v této pilotní verzi činí **0 %**; změna sazby vyžaduje novou prokazatelně přijatou smluvní verzi. Poplatky Stripe, refundace, chargebacky a výplaty zatěžují účet Pořadatele podle jeho smlouvy se Stripe. Podmínkou prodeje je účet s plným Stripe Dashboard a ověřenou odpovědností Stripe za nepokrytá záporná salda a výběr poplatků (`losses_collector=stripe`, `fees_collector=stripe`). Pořadatel nadále odpovídá za své dluhy vůči Stripe a zákazníkům. Platforma nepřebírá financování, zálohy, ručení, správu úschovy ani povinnost dorovnat zůstatek; nelze-li konfiguraci ověřit, nové placené objednávky se neumožní. Tím nejsou změněny podmínky Stripe ani povinnosti Platformy vůči Stripe ze zákona nebo vlastní smlouvy.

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

Pořadatel nesmí přes Platformu nabízet zakázané nebo protiprávní akce. Ukončení spolupráce nesmaže závazky k již zakoupeným vstupenkám a zákonné účetní záznamy. Pořadatel nese vlastní obchodní riziko, bezpečnost, povolení, plnění, reklamace, zákonné refundace a nároky třetích osob vzniklé jeho porušením povinností. V rozsahu dovoleném právem nahradí Platformě prokazatelné, přiměřené a příčinně související náklady a újmu způsobené jeho porušením; nikoli újmu způsobenou samotnou Platformou. Platforma nezaručuje návštěvnost, výnos, solventnost pořadatelů, dostupnost třetích služeb ani vypořádání partnerů. Mezi podnikateli se navrhuje vyloučit náhradu ušlého zisku a nepřímých obchodních ztrát způsobených běžnou nedbalostí Platformy, pokud to zákon dovolí; neomezuje se újma způsobená úmyslně nebo hrubou nedbalostí, újma na přirozených právech člověka, práva slabší strany ani jiné kogentní povinnosti, zejména ochrana osobních údajů. Vymahatelnost konkrétního omezení ověří právník; nebude dovozována z nulové provize. Rozhodné právo: české, s výhradou kogentních pravidel a příslušnosti. Platforma může pozastavit nový prodej při porušení, neověřené identitě, bezpečnostním riziku či změně Stripe způsobilosti; již vzniklé nároky zůstávají zachovány.

### Společné akce (model A)

U společné akce zůstává jediným prodávajícím hlavní pořadatel uvedený před nákupem. Spolupořadatelé uzavírají samostatnou smlouvu mezi sebou, stanoví podíly, uznatelné náklady, rezervu na refundace a způsob vypořádání. Příjem plateb, zákonné refundace a reklamace vůči kupujícímu zajišťuje hlavní pořadatel. Platforma pouze eviduje jednomyslně schválenou verzi podílů, vypočítá orientační vypořádání a zpřístupní podklady. Nepřijímá, nedrží, nerozděluje ani nepřevádí peníze partnerům. Partneři provádějí převody mimo Platformu; doporučený první termín vyúčtování je 72 hodin po skončení akce, nikoli garantovaná dostupnost peněz nebo konečný zánik nároků. Pozdější refundace a spory se vypořádají dodatkem mezi partnery. Změny podílů či prodávajícího nesmí retroaktivně změnit zaplacené objednávky.

### Zásada „příjemce výnosu = nositel nákladů“

Pořadatel, který má nárok na výnos z akce, financuje náklady a ztráty z této akce. U samostatné akce nese 100 %; u společné akce nesou pořadatelé společné doložené náklady, refundace, nevrácenou jistinu sporů, poplatky a potřebu likvidity v poměru schválených podílů na výnosu. Náklad způsobený výlučně konkrétní stranou jejím prokázaným porušením nese tato strana v rozsahu příčinné souvislosti; stejný náklad nelze uplatnit dvakrát. Každý nese své vlastní daně a individuální náklady. Hlavní pořadatel zůstává jediným prodávajícím a splní nároky kupujících a Stripe bez ohledu na vnitřní vypořádání. Při nedostatku prostředků pořadatelé doplní financování z vlastních zdrojů; Platforma neposkytuje úvěr, zálohu, záruku, úschovu ani dorovnání. Rezerva je zadržená likvidita pořadatelů, nikoli náklad nebo peníze Platformy. Vznikne-li Platformě prokazatelná a přiměřená újma či náklad přímo v důsledku porušení povinnosti pořadatele, pořadatel jej nahradí v rozsahu dovoleném zákonem. Náhrada není provizí, nezahrnuje běžné vlastní náklady Platformy ani její vlastní pochybení a nepůsobí proti právům kupujících, Stripe či orgánů veřejné moci. Povinnosti a odpovědnost, které nelze smluvně vyloučit, zejména podle § 2898 občanského zákoníku, zůstávají nedotčeny.

### Elektronický souhlas

Po schválení verze lze přijetí evidovat přihlášeným statutárním zástupcem Pořadatele s MFA a kryptografickým otiskem textu. Toto potvrzení **není kvalifikovaným elektronickým podpisem**; právník musí posoudit dostatečnost zvoleného způsobu pro konkrétní smlouvu.

**Kontrolní seznam:** ověřit všechny IČO a jednatelská oprávnění, skutečné Stripe role, poplatky/chargeback liability, reklamační řád, GDPR přílohu, dobu archivace, možnost elektronického přijetí a znění před zveřejněním.

Právní podklad: [zákon o DPH č. 235/2004 Sb.](https://e-sbirka.gov.cz/sb/2004/235), zejména pravidla dokladů a uchovávání.
