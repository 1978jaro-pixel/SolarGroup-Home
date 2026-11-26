# SolarGroup Home 0.5.5 – Google Kalendár a prebudenie displeja

Stav: **pripravené a otestované v projektovej vetve, čaká na potvrdenie nasadenia.** Na Raspberry Pi sa nič neinštalovalo.
0.5.5 obsahuje všetky opravy počasia a radaru z 0.5.4. Aktualizácia 0.5.3 → 0.5.5 je priama.
Python balíky ani štruktúra databázy sa nemenia (bez `pip`). Dizajn, rozlíšenie 1280 × 800, dotyk, Chromium kiosk,
autostart labwc so swayidle (30 s), HDMI a PV Dashboard v1.4 sa nemenia.

## 1. Google Kalendár – zistené príčiny

| Problém | Príčina |
|---|---|
| **Prepojenie sa nikdy nedokončí** (hlavná chyba) | Návrat z Google na `/api/calendar/google/callback` vyžadoval prihlasovacie cookie. Cookie má `SameSite=Strict`, preto ho prehliadač pri presmerovaní zo stránky `accounts.google.com` neposiela → HTTP 401 „Vyžaduje sa prihlásenie“. Automatické testy to nezachytili (testovací klient cookie posiela vždy). Overené v Chromiu: chránený endpoint po presmerovaní z cudzej stránky 401, priamo 200. |
| Z notebooku sa nedalo prihlásiť | Klient „Desktop app“ vracia prehliadač na `127.0.0.1` – na notebooku to je notebook, nie Pi. Backend prihlásenie mimo displeja Pi odmietal. |
| Nastavenie iba v `backend/.env` cez SSH | Client ID/secret nešlo zadať v dashboarde. |
| Displej na `localhost` odmietnutý | Kontrola porovnávala presný text adresy (`localhost:8080` ≠ `127.0.0.1:8080`). |
| Opätovné prihlásenie = duplicitný zdroj; nové kalendáre účtu sa neobjavili; nejasné chyby | Zdroj sa vždy vkladal nový, zoznam kalendárov sa načítal iba raz, chyby Google sa nezobrazovali. |

Bez zmeny (overené ako správne): OAuth 2.0 s PKCE, rozsah iba na čítanie, šifrované tokeny, obnova cez refresh token,
synchronizácia na pozadí každých 10 min, obnova obrazovky každých 5 min, Europe/Bratislava, offline „Nesynchronizované“.

## 2. Prebudenie displeja – analýza

`swayidle -w timeout 30 'wlopm --off …' resume 'wlopm --on …'` vypína iba obraz (DPMS). Compositor labwc pri vypnutom
obraze dotyk ďalej doručuje oknu Chromia → prvý dotyk zároveň „ťukne“ do aplikácie. Systémové uspávanie aplikácii
nedáva žiadny signál a autostart sa nemá meniť, preto aplikácia meria nečinnosť sama – každý dotyk ide aj do Chromia
na celú obrazovku, takže časovač aplikácie a swayidle začínajú v tej istej chvíli.

Riešenie (`frontend/src/components/WakeGuard.tsx`): 29 s po poslednom dotyku (1 s pred swayidle) sa nad aplikáciu
položí neviditeľná vrstva a zachytávanie udalostí v najskoršej fáze (capture na `window`). Prvý dotyk – celé gesto:
`pointerdown/touchstart` → pohyb → `pointerup/touchend`, emulované `mousedown/mouseup/click`, aj opakované ťuknutie
počas rozsvecovania – sa zahodí, aplikácia prejde na **Môj domov** a vrstva zmizne 0,7 s po zdvihnutí posledného prsta.
Navigácia je bez načítania stránky: prihlásenie, rádio, WebSocket a synchronizácie bežia ďalej. Kým displej spí,
animácie toku energie stoja (šetrí Pi). Predvolene zapnuté na displeji zariadenia (kiosk, 127.0.0.1, localhost),
na notebooku vypnuté; Nastavenia → Tento displej → Prebudenie displeja. Rovnaká chyba v šetriči obrazovky – opravená.

## 3. Výsledky testov

| Test | Výsledok |
|---|---|
| Backend `ruff`, `pytest` | ✅ 90 / 90 (nové: callback bez cookie, jednorazový kód, prihlásenie z notebooku, klient v dashboarde vrátane JSON a odmietnutia „Web application“, opätovné prihlásenie bez duplicity, obnova tokenu, zrušený token `invalid_grant`) |
| Frontend `tsc`, `vitest`, `vite build` | ✅ 68 / 68 (nové: uloženie klienta, vloženie adresy, 5 testov prebudenia) |
| `shellcheck` (ako v CI) | ✅ |
| E2E prebudenie (`e2e/wake-check.mjs`, Chromium, skutočné dotykové udalosti) | ✅ 10 / 10 pri skrátenom čase 3 s aj pri **skutočných 30 s** (vrstva po 28,9 s): ťuknutie na vypínač nič neprepne a otvorí Môj domov, opakované ťuknutie pohltené, dlhý dotyk s posunom pohltený, prihlásenie ostáva, ďalší dotyk ovláda |
| E2E kiosk (`e2e/kiosk-check.mjs`) | ✅ 125 / 125 (1280 × 800, všetky moduly, počasie, radar) |
| Google v Chromiu | ✅ návrat cez cudziu stránku dôjde do backendu, ten vymení kód so **skutočným** Google (s testovacím klientom `invalid_client` – správne) a dashboard ukáže hlásenie |
| Simulácia na „Pi“ | ✅ 0.5.3 → preflight (swayidle 30 s rozpoznaný) → úplná záloha → dry-run → **0.5.5** (`--skip-kiosk`, bez pip, prihlásenie zachované, autostart a konfigurácia `KONFIGURACIA-NEZMENENA`, wake-check 10/10) → **návrat `--code-only` na 0.5.3**; PV Dashboard v1.4 nezmenený |

Neoverené (vyžaduje Pi a váš Google účet): skutočné prihlásenie do Google, dotyk na fyzickom displeji Waveshare.

## 4. Zmenené súbory

Backend: `app/calendar_sync.py`, `app/routers/calendar.py`, `app/main.py`, `app/__init__.py`; `tests/test_calendar.py`.
Frontend: `src/components/WakeGuard.tsx` (nový), `src/components/Screensaver.tsx`, `src/main.tsx`, `src/pages/Calendar.tsx`,
`src/pages/Misc.tsx`, `src/api/types.ts`, `src/styles/global.css`, `src/test/wakeGuard.test.tsx` (nový),
`src/test/calendar.test.tsx`, `e2e/wake-check.mjs` (nový), `package.json`, `package-lock.json`.
Nasadenie: `deploy/pi/sgh-preflight.sh` (iba výpisy). Dokumentácia: `CHANGELOG.md`, `docs/GOOGLE_KALENDAR.md`,
`docs/NASADENIE_0.5.5.md`, `docs/NASADENIE_0.5.5_PI.md`.

## 5. Nasadenie a návrat

Presný postup PowerShell + SSH: [NASADENIE_0.5.5_PI.md](NASADENIE_0.5.5_PI.md) (overenie verzie, odtlačok konfigurácie,
preflight, úplná záloha, dry-run, inštalácia `--skip-kiosk`, kontrola, návrat `--code-only`).
Po nasadení: Google Kalendár podľa [GOOGLE_KALENDAR.md](GOOGLE_KALENDAR.md) (A1–A3).
