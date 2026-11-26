# Google Kalendár v SolarGroup Home (od verzie 0.5.5)

SolarGroup Home zobrazuje udalosti z Google Kalendára na hlavnej obrazovke (karta Kalendár: dnešné
a najbližšie udalosti) aj na stránke **Kalendár** (dnes a najbližšie / týždeň / mesiac).

Spôsoby pripojenia (dajú sa kombinovať):

| Spôsob | Kedy |
|---|---|
| **A. Google účet (OAuth 2.0)** – odporúčané | výber kalendárov, prístup sa dá kedykoľvek zrušiť v účte Google; jednorazovo ~10 min v Google Cloud Console |
| **B. Súkromná adresa iCal** | rýchle pripojenie jedného kalendára bez Google Cloud Console |

Bezpečnosť v oboch prípadoch:
- heslo k účtu Google SolarGroup Home **nikdy nepýta ani neukladá** – zadáva sa iba na stránke `accounts.google.com`;
- prístup je **iba na čítanie** (`https://www.googleapis.com/auth/calendar.readonly`);
- Client secret, obnovovací token Google aj iCal adresa sú v databáze **šifrované** (kľúč `data/secret.key`, práva `0600`);
- tajomstvá sa nikdy neposielajú do prehliadača ani do odpovedí API;
- synchronizácia beží na pozadí každých 10 minút, obrazovka sa obnovuje každých 5 minút;
- bez internetu ostanú posledné udalosti s označením **„Nesynchronizované“**;
- časy sa zobrazujú v pásme **Europe/Bratislava** (aj celodenné udalosti a prechod letný/zimný čas).

---

## A. Google účet (OAuth 2.0)

### A1. Google Cloud Console – jednorazovo (na PC/notebooku)

Prihláste sa účtom, ktorého kalendár chcete zobrazovať. Google rozhranie občas premenúva položky;
v zátvorkách sú staršie názvy.

1. Otvorte <https://console.cloud.google.com/projectcreate>
   - **Project name:** `SolarGroup Home` → **Create**. Hore v lište skontrolujte, že je vybraný tento projekt.
2. Zapnite Calendar API: <https://console.cloud.google.com/apis/library/calendar-json.googleapis.com>
   → **Enable** (Povoliť).
3. **Google Auth Platform** (*APIs & Services → OAuth consent screen*):
   <https://console.cloud.google.com/auth/overview> → **Get started**
   - **App information:** App name `SolarGroup Home`, User support email = váš e-mail → **Next**;
   - **Audience:** **External** → **Next**;
   - **Contact information:** váš e-mail → **Next**; súhlas s pravidlami → **Continue** → **Create**.
4. **Data access** (*Scopes*): <https://console.cloud.google.com/auth/scopes>
   → **Add or remove scopes** → do filtra napíšte `calendar.readonly` → zaškrtnite
   `.../auth/calendar.readonly` („See and download any calendar you can access…“) → **Update** → **Save**.
5. **Audience:** <https://console.cloud.google.com/auth/audience>
   - **Publishing status → Publish app → Confirm** (stav **In production**).
     V stave *Testing* Google obnovovací token po 7 dňoch zruší a synchronizácia by sa zastavila.
     Overenie aplikácie Googlom pre súkromné použitie netreba.
   - (Ak aplikáciu necháte v *Testing*, pridajte svoj účet v časti **Test users** a počítajte
     s opätovným prihlásením každých 7 dní.)
6. **Clients** (*Credentials*): <https://console.cloud.google.com/auth/clients> → **Create client**
   - **Application type:** **Desktop app** (nie *Web application*);
   - **Name:** `SolarGroup Home Pi` → **Create**;
   - v okne s výsledkom kliknite **Download JSON** (súbor `client_secret_….json`), alebo si skopírujte
     **Client ID** (končí `.apps.googleusercontent.com`) a **Client secret** (začína `GOCSPX-`).
     Nové rozhranie zobrazí Client secret celý iba pri vytvorení – preto JSON stiahnite.

Pri klientovi typu *Desktop app* sa **návratová adresa (redirect URI) nikde nezadáva** – Google
automaticky povoľuje `http://127.0.0.1:<port>`; SolarGroup Home používa
`http://127.0.0.1:8080/api/calendar/google/callback`.

### A2. Zadanie klienta v dashboarde (raz)

Dá sa urobiť z notebooku (odporúčané – je tam klávesnica) aj na displeji.

1. Otvorte dashboard (z notebooku `http://192.168.1.192:8080`), prihláste sa.
2. **Nastavenia → Google Kalendár** (alebo **Kalendár**), karta **Prepojené kalendáre**.
3. Do poľa **Client ID** vložte **celý obsah stiahnutého JSON súboru** (otvorte ho v Poznámkovom bloku,
   Ctrl+A, Ctrl+C) – Client secret sa doplní sám. Alebo vyplňte Client ID a Client secret zvlášť.
4. **Uložiť klienta Google.** Údaje sa uložia iba na Raspberry Pi, šifrovane.

(Pokročilé: klienta možno namiesto toho zapísať do `backend/.env` ako `SGH_GOOGLE_CLIENT_ID`
a `SGH_GOOGLE_CLIENT_SECRET`; má potom prednosť pred nastavením v dashboarde.)

### A3. Prihlásenie do Google účtu

**Z notebooku (odporúčané):**
1. V karte **Prepojené kalendáre** kliknite **Pripojiť Google Kalendár** – otvorí sa nová karta Google.
2. Vyberte účet, prihláste sa. Pri upozornení „Google túto aplikáciu neoveril“ → **Rozšírené** →
   **Prejsť na SolarGroup Home (nebezpečné)** – je to vaša vlastná aplikácia.
3. Povoľte „Zobraziť a stiahnuť kalendáre…“ → **Pokračovať**.
4. Karta sa pokúsi otvoriť `http://127.0.0.1:8080/…` a zobrazí **„Nedá sa pripojiť“ – to je správne**
   (adresa 127.0.0.1 ukazuje na notebook, nie na Pi).
5. Skopírujte **celú adresu z adresného riadka** tej karty (obsahuje `code=`), vráťte sa do dashboardu,
   vložte ju do poľa **Adresa po prihlásení** → **Dokončiť prepojenie**. Kód platí niekoľko minút
   a dá sa použiť iba raz.

**Priamo na displeji Raspberry Pi (Chromium kiosk):** **Kalendár → Pripojiť Google Kalendár**;
po povolení sa displej sám vráti do dashboardu s hlásením „Google Kalendár je prepojený“. Na zadanie
e-mailu a hesla na stránke Google treba USB klávesnicu (dotyková klávesnica dashboardu tam nefunguje).

### A4. Výber kalendárov a zobrazenie

- V **Prepojené kalendáre** zapnite kalendáre, ktoré sa majú zobrazovať (predvolene hlavný).
  Nové kalendáre účtu sa pri synchronizácii doplnia (vypnuté), zmazané zmiznú.
- Hlavná obrazovka **Môj domov** ukazuje dnešné a najbližšie udalosti; stránka **Kalendár** deň/týždeň/mesiac.
- **Synchronizovať teraz** spustí synchronizáciu okamžite.

### Opätovné prihlásenie a zrušenie prístupu
- Ak Google prístup zruší (zmena hesla, odobratie prístupu, aplikácia v *Testing*), pri účte sa zobrazí
  chyba a tlačidlo **Prihlásiť znova** – výber kalendárov sa zachová.
- Odpojenie: **Prepojené kalendáre → kôš** (token sa vymaže z Pi) a v účte Google
  <https://myaccount.google.com/connections> → SolarGroup Home → **Odstrániť všetky prepojenia**.

---

## B. Súkromná adresa iCal

1. Na PC: <https://calendar.google.com> → **⚙ Nastavenia** → vľavo vyberte kalendár →
   **Integrovať kalendár** → **Tajná adresa vo formáte iCal** → skopírujte.
2. V dashboarde: **Kalendár → Prepojené kalendáre → Súkromná adresa** → vložte → **Pridať iCal kalendár**.

Adresu nezdieľajte; ak unikne, v Google Kalendári ju **Obnovte** a pridajte novú. Podporované sú aj
`webcal://` a adresy Outlook, iCloud, Nextcloud.

---

## Riešenie problémov

| Hlásenie | Príčina a riešenie |
|---|---|
| tlačidlo **Pripojiť Google Kalendár** je sivé | najprv uložte klienta Google (A2) |
| „Klient je typu Web application“ | vytvorte klienta typu **Desktop app** (A1 krok 6) |
| Google: `Error 400: redirect_uri_mismatch` | klient nie je *Desktop app*, alebo služba nebeží na porte 8080 – nastavte `SGH_GOOGLE_REDIRECT_URI=http://127.0.0.1:<port>/api/calendar/google/callback` v `backend/.env` |
| Google: `Error 403: access_denied` | aplikácia je v *Testing* a účet nie je v **Test users** → A1 krok 5 |
| „Google odmietol prihlásenie (invalid_client)“ | nesprávny Client ID/secret → **Zmeniť klienta** a vložte JSON znova |
| „Google odmietol prihlásenie (invalid_grant)“ | kód už bol použitý alebo vypršal → **Pripojiť Google Kalendár** znova a adresu vložte hneď |
| „Prihlásenie vypršalo alebo je neplatné“ | od kliknutia na Pripojiť prešlo viac ako 10 min, alebo sa medzitým reštartovala služba → znova |
| „Vložte celú adresu z adresného riadka“ | skopírovaná bola iba časť adresy – musí obsahovať `state=` aj `code=` |
| „Google API … accessNotConfigured / PERMISSION_DENIED“ | Calendar API nie je zapnuté v projekte (A1 krok 2) |
| „… vypršal (invalid_grant) – prihláste sa znova“ po 7 dňoch | aplikácia je v *Testing* → **Publish app** (A1 krok 5) a **Prihlásiť znova** |
| „Nesynchronizované – posledné údaje …“ | Pi nemá internet alebo Google neodpovedá; zobrazené sú posledné uložené udalosti |

### Prečo predtým prepojenie nefungovalo (opravené v 0.5.5)
Návratová adresa z Google (`/api/calendar/google/callback`) vyžadovala prihlasovacie cookie dashboardu.
Cookie má z bezpečnostných dôvodov `SameSite=Strict`, a preto ho prehliadač pri návrate zo stránky
`accounts.google.com` neposlal – backend odpovedal „Vyžaduje sa prihlásenie“ (HTTP 401) a prepojenie
sa nikdy nedokončilo. Overené v Chromiu. Návrat teraz chráni jednorazový `state` (10 min) a PKCE.
Ďalej: prihlásenie bolo možné iba na displeji Pi (z notebooku chyba), klient sa dal nastaviť iba
v `backend/.env`, displej s adresou `localhost` bol odmietnutý, nové kalendáre účtu sa nedopĺňali
a opätovné prihlásenie vytváralo duplicitný zdroj.
