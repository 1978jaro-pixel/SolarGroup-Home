# Nasadenie 0.5.5 na Raspberry Pi – PowerShell + SSH

0.5.5 obsahuje všetky opravy 0.5.4 (počasie, radar) + Google Kalendár + prebudenie displeja.
Ak je na Pi 0.5.3, inštaluje sa priamo 0.5.5 (0.5.4 netreba).

Pi: `solargroup@192.168.1.192` · displej Waveshare 10.1DP-CAPLCD 1280 × 800 · Chromium kiosk · labwc/Wayland.

Čo sa **nezmení** (inštalátor do toho nezasahuje, overuje sa kontrolnými súčtami pred a po):
`~/.config/labwc/autostart` (vrátane `swayidle -w timeout 30 'wlopm --off ""' resume 'wlopm --on ""' &`),
ostatné súbory v `~/.config/labwc/`, `~/.config/solargroup-home/kiosk.env`, skripty kiosku
(`--skip-kiosk`), `/boot/firmware/config.txt` a `cmdline.txt` (HDMI, rozlíšenie, dotyk), `backend/.env`,
databáza s prihlasovacími údajmi a nastaveniami, `/home/solargroup/solar-dashboard-v1.4` (odtlačok pred a po).

Ak niektorý krok vypíše `✘`, `NEPOKRAČUJTE`, `CHYBA` alebo iný výsledok, než je uvedený – **zastavte a pošlite výstup**.

---

## A. Windows – PowerShell

**A1. Stiahnutie** (v prehliadači prihlásenom na GitHub, uloží sa do priečinka Stiahnuté súbory):
- https://github.com/1978jaro-pixel/SolarGroup-Home/raw/claude/epic-einstein-cmyx90/kontrola/solargroup-home-pi-0.5.5.tar.gz
- https://github.com/1978jaro-pixel/SolarGroup-Home/raw/claude/epic-einstein-cmyx90/kontrola/solargroup-home-pi-0.5.5.tar.gz.sha256

**A2. Kontrola súčtu a prenos na Pi** (PowerShell):
```powershell
cd $HOME\Downloads
$ocakavany = (Get-Content .\solargroup-home-pi-0.5.5.tar.gz.sha256).Split(" ")[0]   # porovnajte aj so SHA-256 v správe
$skutocny  = (Get-FileHash .\solargroup-home-pi-0.5.5.tar.gz -Algorithm SHA256).Hash.ToLower()
if ($skutocny -eq $ocakavany) { "SHA-256 OK: $skutocny" } else { "CHYBA: $skutocny" }
scp .\solargroup-home-pi-0.5.5.tar.gz .\solargroup-home-pi-0.5.5.tar.gz.sha256 solargroup@192.168.1.192:~/
ssh solargroup@192.168.1.192
```
Ďalšie príkazy sa zadávajú už na Pi (v SSH relácii).

---

## B. Raspberry Pi – SSH

**B1. Skutočná nainštalovaná verzia** (nič nemení):
```bash
APP=$(systemctl show -p WorkingDirectory --value solargroup-home | sed 's#/backend$##'); echo "aplikácia: $APP"
sed -n 's/^__version__ = //p' "$APP/backend/app/__init__.py"        # očakávané: "0.5.3"
systemctl is-active solargroup-home                                  # active
curl -s http://127.0.0.1:8080/api/health; echo                      # {"status":"ok",...}
```
Ak verzia nie je `"0.5.3"`, zastavte a pošlite výstup.

**B2. Odtlačok konfigurácie, ktorá sa nesmie zmeniť** (nič nemení, iba kópia a kontrolné súčty):
```bash
mkdir -p ~/sgh-pred-0.5.5 && cd ~/sgh-pred-0.5.5
cp -a ~/.config/labwc ./labwc
[ -d ~/.config/solargroup-home ] && cp -a ~/.config/solargroup-home ./solargroup-home-config
for f in /boot/firmware/config.txt /boot/firmware/cmdline.txt; do [ -f "$f" ] && cp -p "$f" .; done
sha256sum ~/.config/labwc/* ~/.config/solargroup-home/* /boot/firmware/config.txt /boot/firmware/cmdline.txt 2>/dev/null > ~/sgh-pred-0.5.5/SHA256-konfiguracia
cat ~/sgh-pred-0.5.5/SHA256-konfiguracia
grep -n "swayidle" ~/.config/labwc/autostart        # musí vypísať riadok so „timeout 30“
grep -v '^#' ~/.config/labwc/autostart | grep -E -o "https?://[^ '\"]+" ; grep SGH_ ~/.config/solargroup-home/kiosk.env 2>/dev/null  # adresa kiosku
pgrep -a swayidle                                    # beží
cd ~
```

**B3. Rozbalenie balíka:**
```bash
cd ~ && sha256sum -c solargroup-home-pi-0.5.5.tar.gz.sha256          # solargroup-home-pi-0.5.5.tar.gz: OK
mkdir -p ~/sgh-055 && tar -xzf solargroup-home-pi-0.5.5.tar.gz -C ~/sgh-055
cd ~/sgh-055/solargroup-home-pi-0.5.5 && cat VERSION                  # 0.5.5
```

**B4. Predbežná kontrola** (nič nemení):
```bash
./sgh-preflight.sh
```
Očakávané: `nainštalovaná verzia: 0.5.3, nová: 0.5.5`, `Python balíky sa nemenia`, `uspávanie displeja po 30 s`, dostupné
`api.open-meteo.com`, `api.rainviewer.com`, `tile.openstreetmap.org`, posledný riadok `kontrola prešla`.

**B5. Úplná záloha** (služba stojí ~1 minútu, displej krátko ukáže chybu pripojenia):
```bash
./sgh-full-backup.sh
B=$(ls -d ~/solargroup-home-backups/UPLNA-* | tail -1); echo "$B"
(cd "$B" && sha256sum -c --quiet SHA256SUMS && echo ZALOHA-OK)
```
Záloha obsahuje celú aplikáciu (aj `.venv`, `backend/.env`, databázu), súbor služby, `labwc-autostart`,
nastavenia a skripty kiosku a crontab. Odporúčaná kópia aj mimo Pi (z PowerShellu na PC):
`scp -r solargroup@192.168.1.192:~/solargroup-home-backups/UPLNA-* $HOME\Downloads\`

**B6. Dry-run** (nič nemení):
```bash
./install-pi-update.sh --dry-run --skip-kiosk
```
Plán musí obsahovať `NEMENÍ SA: backend/data, backend/.env, .venv, služba systemd, …solar-dashboard-v1.4`,
**nesmie** obsahovať `pip install`, `skripty kiosku` ani `autostart labwc`. Končí `skúšobný režim dokončený – nič sa nezmenilo`.

**B7. Inštalácia** (potvrdiť `a`):
```bash
./install-pi-update.sh --skip-kiosk
```
Očakávané: `záloha: …-v0.5.3`, `súbory nahradené`, `backend beží, verzia 0.5.5`, `… solar-dashboard-v1.4 nezmenený`.
Pri chybe sa inštalátor sám vráti na 0.5.3.

**B8. Kontrola po inštalácii:**
```bash
sed -n 's/^__version__ = //p' "$APP/backend/app/__init__.py"        # "0.5.5"
curl -s http://127.0.0.1:8080/api/health; echo
sha256sum -c --quiet ~/sgh-pred-0.5.5/SHA256-konfiguracia && echo KONFIGURACIA-NEZMENENA
grep -n "swayidle" ~/.config/labwc/autostart && pgrep -a swayidle
journalctl -u solargroup-home -n 20 --no-pager | grep -i "počasie\|open-meteo\|error" || true
```
`KONFIGURACIA-NEZMENENA` musí byť vypísané; riadok so `swayidle … timeout 30` a bežiaci proces `swayidle`.

**B9. Načítanie novej verzie na displeji** (Chromium má ešte starú stránku):
```bash
~/solargroup-home-kiosk/sgh-kiosk.sh --status && ~/solargroup-home-kiosk/sgh-kiosk.sh --restart
```
Ak `--status` hlási, že kiosk nebeží cez tento skript (Chromium spúšťa priamo autostart), použite `sudo reboot` –
po reštarte autostart spustí kiosk aj uspávanie displeja rovnako ako doteraz.

**B10. Kontrola na displeji:**
- karta Počasie: skutočná teplota a stav (napr. sneženie), stránka Počasie: „Zdroj: Open-Meteo“ a čas aktualizácie;
- Radar: súvislá mapa s mestami, cestami a hranicami, polopriehľadné zrážky, Prehrať/Zastaviť, časová os;
- dotyk funguje, rozloženie 1280 × 800 bez posúvania, ostatné moduly ako predtým;
- **uspávanie a prebudenie:** otvorte napr. Svetlá, 30 s sa nedotýkajte → displej zhasne. Ťuknite **priamo na vypínač**
  → displej sa rozsvieti a zobrazí **Môj domov**, vypínač sa **neprepne**. Ďalšie ťuknutie už ovláda normálne.
  Hrajúce rádio pri tom nesmie prestať hrať a prihlásenie ostáva;
- **Google Kalendár:** postup `docs/GOOGLE_KALENDAR.md` (A1 Google Cloud Console → A2 klient v dashboarde →
  A3 prihlásenie z notebooku) → udalosti na Môj domov;
- PV Dashboard v1.4 funguje ako predtým.

---

## C. Návrat na 0.5.3 (ak treba)

```bash
BK=$(ls -d ~/solargroup-home-backups/2*-v0.5.3 | tail -1); echo "$BK"
"$BK/sgh-rollback.sh" --code-only "$BK"     # vráti aplikáciu a údaje; autostart a kiosk NEMENÍ
sha256sum -c --quiet ~/sgh-pred-0.5.5/SHA256-konfiguracia && echo KONFIGURACIA-NEZMENENA
~/solargroup-home-kiosk/sgh-kiosk.sh --restart   # alebo: sudo reboot
```
Posledná možnosť (aj `.venv`, `.env`, systemd): postup v `$B/OBNOVA.txt` z kroku B5.
Pôvodný autostart je vždy aj v `~/sgh-pred-0.5.5/labwc/autostart`.
