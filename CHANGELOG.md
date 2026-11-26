# Changelog – SolarGroup Home

## 0.5.5 – 26. 11. 2026 – Google Kalendár, prebudenie displeja (obsahuje všetky opravy 0.5.4)

### Opravené – Google Kalendár
- **Prepojenie s Google sa nikdy nedokončilo.** Návratová adresa z Google (`/api/calendar/google/callback`)
  vyžadovala prihlasovacie cookie dashboardu, ktoré má `SameSite=Strict` – prehliadač ho pri návrate zo stránky
  `accounts.google.com` neposiela, backend odpovedal HTTP 401 „Vyžaduje sa prihlásenie“. Overené v Chromiu
  (cudzia stránka → presmerovanie → 401, priamo → 200). Návrat teraz chráni jednorazový `state` (10 min) + PKCE.
- **Prihlásenie z notebooku nebolo možné** (klient „Desktop app“ vracia prehliadač na 127.0.0.1). Teraz sa Google
  otvorí v novej karte a adresa z adresného riadka sa vloží do dashboardu → **Dokončiť prepojenie**.
- **Klient Google sa dal nastaviť iba v `backend/.env` na Pi.** Teraz v dashboarde (Kalendár / Nastavenia →
  Google Kalendár): Client ID + secret alebo celý stiahnutý JSON; uložené šifrovane, `.env` má prednosť.
- Displej otvorený cez `localhost` (nie `127.0.0.1`) bol odmietnutý – teraz sa po prihlásení vráti na pôvodnú adresu.
- Opätovné prihlásenie toho istého účtu vytváralo duplicitný zdroj – teraz obnoví token a zachová výber kalendárov;
  pri zrušenom prístupe (`invalid_grant`) tlačidlo **Prihlásiť znova**.
- Zoznam kalendárov účtu sa pri každej synchronizácii aktualizuje (nové pribudnú vypnuté, zmazané zmiznú).
- Nový obnovovací token od Google sa uloží; zrušený access token (HTTP 401) sa raz obnoví; chyby Google
  (`redirect_uri_mismatch`, `invalid_client`, `accessNotConfigured`…) sa zobrazia s kódom.
- Nový návod `docs/GOOGLE_KALENDAR.md` – Google Cloud Console krok za krokom (Google Auth Platform).

### Opravené – prebudenie uspaného displeja
- **Prvý dotyk na zhasnutom displeji stlačil tlačidlo pod prstom.** `swayidle` + `wlopm --off` vypne iba obraz,
  labwc dotyk ďalej doručuje do Chromia. Aplikácia teraz meria nečinnosť rovnako ako swayidle (30 s) a sekundu
  pred uspaním položí nad obrazovku neviditeľnú vrstvu: prvý dotyk – celé gesto vrátane zdvihnutia prsta,
  emulovaných mouse/click udalostí a opakovaného ťuknutia počas rozsvecovania – iba zobudí a otvorí **Môj domov**.
  Ďalší samostatný dotyk ovláda normálne. Prihlásenie, rádio a procesy na pozadí bežia ďalej (bez načítania stránky).
- Predvolene zapnuté na displeji zariadenia (kiosk / 127.0.0.1 / localhost), na notebooku vypnuté;
  **Nastavenia → Tento displej → Prebudenie displeja** (Vypnuté / 30 s / 1 min / 5 min).
- Rovnaká chyba v šetriči obrazovky aplikácie (čierna plocha zmizla už pri dotyku) – opravená.
- Autostart labwc, swayidle, wlopm, kiosk ani HDMI sa nemenia. Preflight iba vypíše čas swayidle.

### Testy
- Backend 90 (nové a rozšírené: callback bez cookie, prihlásenie z notebooku, klient v dashboarde, opätovné prihlásenie,
  zrušený token). Frontend 68 (nové: klient Google, vloženie adresy, prebudenie displeja).
- Nový `frontend/e2e/wake-check.mjs` – skutočné dotykové udalosti v Chromiu (ťuknutie, dlhý dotyk s posunom,
  opakované ťuknutie): 10/10 pri 3 s aj pri skutočných 30 s. Kiosk 125/125.

## 0.5.4 – 26. 11. 2026 – oprava počasia a radaru zrážok

### Opravené
- **Počasie ukazovalo vymyslené hodnoty (≈ 12 °C, jasno).** V DEMO režime backend nahrádzal počasie simulovaným
  adaptérom. Počasie je teraz vždy skutočné z Open-Meteo (Žilina 49,2231 N / 18,7394 E, Europe/Bratislava),
  nezávisle od DEMO režimu zariadení. Pri nedostupnosti API: posledná uložená predpoveď s označením
  „Nesynchronizované“ a časom, bez nej OFFLINE – nikdy vymyslené hodnoty.
- **Počasie sa označovalo ako neaktuálne už po 2 minútach**, hoci sa obnovuje každých 10 minút. Hranica je 30 minút.
- **Opakované volanie Open-Meteo po chybe** pri každom načítaní stránky. Po chybe ďalší pokus o 1 → 2 → … 10 min,
  pri limite (HTTP 429) podľa `Retry-After` (najviac 1 h); súbežné žiadosti = jedno volanie.
- **Radar: „modrý obdĺžnik“ cez mapu.** Bezplatná úroveň RainViewer má dlaždice najviac pri priblížení 7
  (vyššie vracia nepriehľadnú chybovú dlaždicu „Zoom Level Not Supported“) a ignoruje voľbu farieb; sneh vykresľuje
  ako veľkú svetlomodrú plochu, ktorá sa pri 4× zväčšenej dlaždici a 75 % krytí rozliala cez mapu. Teraz: dlaždice
  512 px (rozlíšenie ako priblíženie 8), krytie 60 %, chybové (paletové) dlaždice backend odmietne, priblíženie 7–11.
- **Mapový podklad:** väčšia oblasť (celá obrazovka aj pri najmenšom priblížení), najviac 2 súčasné spojenia
  na OpenStreetMap (pravidlá OSM), nenačítaná dlaždica sa raz skúsi znova.
- **Legenda radaru** podľa skutočných farieb RainViewer: zvlášť dážď a sneh.

### Výkon (Raspberry Pi 4, 1 GB RAM)
- V pamäti najviac 2 vrstvy radaru (aktuálna a nasledujúca) namiesto všetkých 13 snímok.
- Nečinný radar: hlavné vlákno 0,1 %, prehrávanie 1,2 %, JS heap 9,5 MB; backend ~118 MB.

### Testy
- Backend 88 (nové: skutočné počasie v DEMO, hranica neaktuálnosti, spätný odklad pri 429/výpadku, chybová dlaždica).
- Nový `frontend/e2e/radar-check.mjs` (súvislá mapa pri priblížení 7–11, priehľadné dlaždice, animácia, 2 vrstvy,
  výpadok, uvoľnenie).

## 0.5.3 – 31. 10. 2026
- Fotovoltika: biela Tesla a tyrkysovozelené panely podľa predlohy.

## 0.5.2 – 31. 10. 2026
- Fotovoltika na bielom pozadí.

## 0.5.1 – 31. 10. 2026
- E4 počasie (7 dní, detail dňa, radar) a optimalizácia výkonu tokov energie (0.4.1).
