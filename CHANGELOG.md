# Changelog – SolarGroup Home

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
