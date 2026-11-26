# SolarGroup Home 0.5.4 – oprava počasia a radaru zrážok

Stav: **pripravené a otestované v projektovej vetve, čaká na potvrdenie nasadenia.**
Na Raspberry Pi sa nič neinštalovalo. SolarGroup PV Dashboard v1.4 sa nemení (skripty ho iba čítajú).
Bod návratu v repozitári: commit `2b8d9a5` (0.5.3), lokálny tag `pred-opravou-pocasia-0.5.3`.

Zariadenie: Raspberry Pi 4 (1 GB RAM), Waveshare 10.1DP-CAPLCD **1280 × 800**, Chromium kiosk, labwc/Wayland.
Aktualizácia **0.5.3 → 0.5.4** mení iba backend počasia/radaru a stránku radaru. Dizajn, fotovoltika, kúrenie,
klíma, kamery, rádio, svetlá, rolety, vrátnik, prihlasovanie, kiosk, HDMI, dotyk a uspávanie displeja sa nemenia.
Python balíky ani databáza sa nemenia (bez `pip`).

## 1. Zistené príčiny

| Problém | Príčina |
|---|---|
| ≈ 12 °C a jasno, hoci v Žiline ≈ 0 °C a sneží | V **DEMO režime** backend nahrádzal počasie simulovaným adaptérom (`DemoWeather`: pevne 12–14 °C, kódy jasno/polojasno). Open-Meteo sa vôbec nevolalo. Overené: Open-Meteo v rovnakom čase hlásilo pre Žilinu 0,9 °C, pocitovo −2,8 °C, zamračené. |
| (skryté) údaje sa po 2 min označili ako neaktuálne | Všeobecná hranica 120 s pre zariadenia sa uplatnila aj na počasie obnovované každých 10 min. |
| (skryté) opakované volanie API po chybe | Po chybe sa Open-Meteo volalo pri každom načítaní stránky – pri limite (HTTP 429) sa limit ďalej vyčerpával. |
| Modrý obdĺžnik cez mapu radaru | RainViewer (bezplatná úroveň, overené 26. 11. 2026): dlaždice existujú **najviac pri priblížení 7**, vyššie vracia nepriehľadnú chybovú dlaždicu „Zoom Level Not Supported“; voľba farebnej schémy sa ignoruje; sneh (voľba `snow`) sa kreslí ako veľké súvislé svetlomodré plochy. Dlaždica 256 px pri priblížení 7 sa na mape (priblíženie 9) 4× zväčšila na 1024 px a s krytím 75 % zakryla mapu – počas sneženia nad Žilinou vznikla veľká modrá plocha s rovnými okrajmi dlaždíc. |
| Mapa iba po okrajoch | Kombinácia vyššie + pri najmenšom priblížení boli okraje mimo povolenej oblasti mapových dlaždíc. HTTP, CORS ani CSP chyby neboli (všetko ide cez vlastný backend, CSP bez zmeny). |

## 2. Opravy

- Počasie vždy z Open-Meteo (Žilina 49,2231 N / 18,7394 E, Europe/Bratislava) aj v DEMO režime; zariadenia ostávajú DEMO.
- Neaktuálne až po 30 min; pri výpadku posledná uložená predpoveď s označením „Nesynchronizované · HH:MM“, inak OFFLINE.
- Po chybe ďalší pokus o 1 → 2 → … 10 min; pri HTTP 429 podľa `Retry-After` (najviac 1 h); súbežné žiadosti = 1 volanie.
- Radar: dlaždice 512 px pri priblížení 7 (rozlíšenie ako 8), krytie 60 %, chybové (paletové) dlaždice backend
  odmietne, priblíženie mapy 7–11, oblasť mapy celé SK a susedia, najviac 2 súbežné spojenia na OSM,
  opakovanie nenačítanej dlaždice, legenda dážď/sneh podľa skutočných farieb, v pamäti najviac 2 vrstvy radaru.
- Preflight varuje, ak služba vráti HTTP 429/403.

![Radar 1280 × 800](oprava-0.5.4/radar-1280x800.webp)

Ďalšie: [Počasie 1280 × 800](oprava-0.5.4/pocasie-1280x800-testove-data.webp),
[Domov 1280 × 800](oprava-0.5.4/domov-1280x800-testove-data.webp) – **testové údaje**: Open-Meteo malo pre zdieľanú IP
adresu vývojového cloudu vyčerpaný denný limit, preto náhľad počasia používa testovaciu predpoveď vloženú do
vývojovej databázy (nie je súčasťou balíka). Skutočné údaje Open-Meteo boli overené priamym volaním API.

## 3. Výsledky testov

| Test | Výsledok |
|---|---|
| Backend `ruff`, `pytest` | ✅ 88 / 88 (nové: skutočné počasie v DEMO, hranica neaktuálnosti, odklad pri 429/výpadku, chybová dlaždica radaru) |
| Frontend `tsc`, `vitest`, `vite build` | ✅ 61 / 61 |
| `npm audit` / `shellcheck` | ✅ 0 zraniteľností / bez chýb |
| E2E kiosk (`e2e/kiosk-check.mjs`) | ✅ 125 / 125 – vrátane 1280 × 800: bez posúvania, všetky moduly, počasie (7 dní, 24 h, deň, radar) |
| E2E radar (`e2e/radar-check.mjs`, nový, 1280 × 800, skutočný RainViewer + OSM) | ✅ 12 / 12 – súvislá mapa pri priblížení 7, 9, 11 (24/24, 18/18), žiadna chybná dlaždica, radar iba ≤ 7, RGBA dlaždice, krytie 0,6, animácia so skutočnými časmi 18:40 → 20:40, najviac 2 vrstvy, ručná časová os, výpadok = hlásenie, uvoľnenie |
| Open-Meteo API | ✅ overené priamo (Žilina 0,9 °C, zamračené, Europe/Bratislava); ⚠️ z cloudu potom 429 (limit zdieľanej IP) – aplikácia správne ukázala OFFLINE a čakala podľa `Retry-After` |
| Výkon (Chromium, 1280 × 800) | ✅ nečinný radar 0,1 % hlavného vlákna, prehrávanie 1,2 %, JS heap 9,5 MB; počasie 0 prekreslení; backend ~118 MB |
| Simulácia na „Pi“ | ✅ 0.5.3 (chyba reprodukovaná: DEMO počasie 12 °C) → preflight → úplná záloha → dry-run → **0.5.4** (bez pip, nastavenia zachované, počasie `live`, zariadenia `demo`, radar 200, priblíženie 8 → 404) → **návrat inštalátorom na 0.5.3** → znovu 0.5.4 → **úplná obnova na 0.5.3**; PV Dashboard v1.4 nezmenený |

Neoverené (vyžaduje Pi): výkon a plynulosť mapy dotykom na Pi 4, skutočné Open-Meteo z IP adresy domácnosti.

## 4. Zmenené súbory

`backend/app/adapters/__init__.py`, `adapters/live.py`, `adapters/demo.py` (odstránené simulované počasie),
`adapters/openmeteo.py`, `routers/devices.py`, `weather_maps.py`, `__init__.py`; `backend/tests/conftest.py`,
`tests/test_weather.py`; `frontend/src/pages/WeatherRadar.tsx`, `styles/weather.css`, `package.json`,
`package-lock.json`, `e2e/radar-check.mjs` (nový); `deploy/pi/sgh-preflight.sh`; `scripts/build-pi-package.sh`;
`CHANGELOG.md` (nový); `docs/NASADENIE_0.5.4.md`, `docs/oprava-0.5.4/`.

## 5. Balík

- [solargroup-home-pi-0.5.4.tar.gz](https://github.com/1978jaro-pixel/SolarGroup-Home/raw/claude/epic-einstein-cmyx90/kontrola/solargroup-home-pi-0.5.4.tar.gz) (17 MB)
- [solargroup-home-pi-0.5.4.tar.gz.sha256](https://github.com/1978jaro-pixel/SolarGroup-Home/raw/claude/epic-einstein-cmyx90/kontrola/solargroup-home-pi-0.5.4.tar.gz.sha256)
- SHA-256: `b285c064878261b8f0812c1620065b52fa7729543189387f99ed0a70d3786428`

## 6. Postup nasadenia (až po potvrdení)

```bash
# PC
scp solargroup-home-pi-0.5.4.tar.gz solargroup-home-pi-0.5.4.tar.gz.sha256 solargroup@<adresa-pi>:~/
# Pi
cd ~ && sha256sum -c solargroup-home-pi-0.5.4.tar.gz.sha256          # OK
mkdir -p ~/sgh-054 && tar -xzf solargroup-home-pi-0.5.4.tar.gz -C ~/sgh-054
cd ~/sgh-054/solargroup-home-pi-0.5.4 && cat VERSION                  # 0.5.4
./sgh-preflight.sh                 # 1. kontrola bez zmien: „0.5.3 → 0.5.4“, „Python balíky sa nemenia“,
                                   #    Open-Meteo, RainViewer a OSM dostupné (pri 429 varovanie), „kontrola prešla“
./sgh-full-backup.sh               # 2. úplná záloha 0.5.3 (~1 min výpadok)
./install-pi-update.sh --dry-run   # 3. plán bez zmien („NEMENÍ SA: backend/data, backend/.env, .venv, …“)
./install-pi-update.sh             # 4. aktualizácia; pri chybe automatický návrat na 0.5.3
~/solargroup-home-kiosk/sgh-kiosk.sh --restart                       # 5. nová verzia na displeji
curl -s http://127.0.0.1:8080/api/health; echo
```

6. Kontrola na displeji: karta Počasie ukazuje skutočnú teplotu a stav (napr. sneženie), stránka Počasie
   „Zdroj: Open-Meteo“ a čas aktualizácie; Radar: súvislá mapa s mestami a hranicami, polopriehľadné zrážky,
   Prehrať/Zastaviť, posúvanie časovej osi; ostatné moduly a uspávanie displeja ako predtým.

## 7. Návrat na 0.5.3

```bash
BK=$(ls -d ~/solargroup-home-backups/2*-v0.5.3 | tail -1); echo "$BK"
"$BK/sgh-rollback.sh" "$BK"
~/solargroup-home-kiosk/sgh-kiosk.sh --restart
```
Posledná možnosť: `~/solargroup-home-backups/UPLNA-<dátum>-v0.5.3/OBNOVA.txt`.
Nastavenia, databáza, `backend/.env` a účty ostávajú pri aktualizácii aj návrate (overené v simulácii).
