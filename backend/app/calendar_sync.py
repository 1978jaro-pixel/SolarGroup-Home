"""Kalendár: Google Calendar API (OAuth 2.0, iba čítanie) a súkromná iCal adresa.

* Tokeny a iCal adresy sú v databáze iba zašifrované (``SecretStore``);
  do prehliadača sa nikdy neposielajú.
* Synchronizácia beží na pozadí (``sync_all``) a neblokuje dashboard; výsledok sa ukladá
  do SQLite, takže pri výpadku internetu sa zobrazia posledné uložené udalosti
  (označené ako nesynchronizované).
* Časové pásmo domácnosti (Europe/Bratislava) – udalosti sa ukladajú v miestnom čase s posunom.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import time
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, quote, urlparse
from zoneinfo import ZoneInfo

import httpx
import icalendar
import recurring_ical_events

from .db import Database
from .radio import RadioError, validate_stream_url
from .secrets_store import SecretStore

log = logging.getLogger("solargroup_home.calendar")

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"  # noqa: S105 – adresa, nie heslo
GOOGLE_API = "https://www.googleapis.com/calendar/v3"
SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
PAST_DAYS = 7
FUTURE_DAYS = 62
MAX_ICS_BYTES = 5 * 1024 * 1024


class CalendarError(ValueError):
    """Chyba konfigurácie alebo vstupu (HTTP 400)."""


LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}
CLIENT_ID_SUFFIX = ".apps.googleusercontent.com"
PENDING_S = 600


def is_loopback(host: str | None) -> bool:
    return (host or "").lower() in LOOPBACK


def parse_client(client_id: str, client_secret: str = "") -> tuple[str, str]:
    """Client ID a secret z formulára alebo z vloženého JSON súboru stiahnutého z Google Cloud."""
    raw = client_id.strip()
    if raw.startswith("{"):
        try:
            j = json.loads(raw)
        except ValueError as exc:
            raise CalendarError("Vložený text nie je platný JSON súbor klienta Google") from exc
        if "web" in j:
            raise CalendarError(
                "Klient je typu „Web application“ – vytvorte klienta typu „Desktop app“ (návod)"
            )
        j = j.get("installed") or {}
        raw, client_secret = str(j.get("client_id", "")), str(j.get("client_secret", ""))
    client_secret = client_secret.strip()
    if not raw.endswith(CLIENT_ID_SUFFIX) or len(raw) > 200 or " " in raw:
        raise CalendarError(f"Client ID musí končiť na {CLIENT_ID_SUFFIX}")
    if not client_secret or len(client_secret) > 200 or " " in client_secret:
        raise CalendarError("Chýba Client secret")
    return raw, client_secret


def parse_callback(text: str) -> dict[str, str]:
    """Parametre code/state/error z adresy, na ktorú Google po prihlásení presmeroval."""
    text = text.strip()
    q = urlparse(text).query if "://" in text else text.lstrip("?")
    params = {k: v[0] for k, v in parse_qs(q).items() if v}
    if not params.get("error") and not (params.get("code") and params.get("state")):
        raise CalendarError(
            "Vložte celú adresu z adresného riadka (začína http://127.0.0.1… a obsahuje code=)"
        )
    return params


def _google_error(r: httpx.Response) -> str:
    try:
        j = r.json()
    except ValueError:
        return f"HTTP {r.status_code}"
    err = j.get("error")
    if isinstance(err, dict):  # Calendar API
        return str(err.get("status") or err.get("message") or r.status_code)[:80]
    return str(err or r.status_code)[:80]


def _iso(dt: datetime | date, tz: ZoneInfo) -> tuple[str, bool]:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz).isoformat(timespec="minutes"), False
    return dt.isoformat(), True


def parse_ics(data: bytes, start: datetime, end: datetime, tz: ZoneInfo) -> list[dict]:
    """Udalosti z iCal (vrátane opakovaných) v intervale <start, end)."""
    try:
        cal = icalendar.Calendar.from_ical(data)
    except ValueError as exc:
        raise CalendarError("Adresa nevracia platný iCal kalendár") from exc
    events = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        s = ev.get("DTSTART")
        if s is None:
            continue
        e = ev.get("DTEND")
        s_iso, all_day = _iso(s.dt, tz)
        if e is not None:
            e_iso, _ = _iso(e.dt, tz)
        elif all_day:
            e_iso = (s.dt + timedelta(days=1)).isoformat()
        else:
            e_iso = s_iso
        events.append(
            {
                "uid": str(ev.get("UID", uuid.uuid4().hex)),
                "title": str(ev.get("SUMMARY", "(bez názvu)"))[:300],
                "location": str(ev.get("LOCATION", ""))[:300],
                "start": s_iso,
                "end": e_iso,
                "all_day": all_day,
            }
        )
    return events


def google_event(item: dict, tz: ZoneInfo) -> dict | None:
    if item.get("status") == "cancelled":
        return None
    s, e = item.get("start", {}), item.get("end", {})
    if "date" in s:
        start, end, all_day = s["date"], e.get("date", s["date"]), True
    elif "dateTime" in s:
        start = _iso(datetime.fromisoformat(s["dateTime"]), tz)[0]
        end = _iso(datetime.fromisoformat(e.get("dateTime", s["dateTime"])), tz)[0]
        all_day = False
    else:
        return None
    return {
        "uid": item.get("id", uuid.uuid4().hex),
        "title": (item.get("summary") or "(bez názvu)")[:300],
        "location": (item.get("location") or "")[:300],
        "start": start,
        "end": end,
        "all_day": all_day,
    }


class CalendarService:
    def __init__(
        self,
        db: Database,
        settings,
        secrets_store: SecretStore,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.db = db
        self.settings = settings
        self.secrets = secrets_store
        self.transport = transport
        self.tz = ZoneInfo(settings.timezone)
        # state → (code_verifier, čas, adresa na návrat po prihlásení)
        self._pending: dict[str, tuple[str, float, str]] = {}
        self._tokens: dict[str, tuple[str, float]] = {}
        self._lock = asyncio.Lock()

    def client(self, timeout: float = 15.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self.transport,
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            max_redirects=5,
        )

    # --- Google OAuth 2.0 (PKCE) -------------------------------------------
    # Klient typu „Desktop app“: Google vráti prehliadač na http://127.0.0.1:<port>/… (loopback).
    # Na displeji Pi návrat príde priamo do backendu. Na notebooku adresa 127.0.0.1 ukazuje na
    # notebook (stránka sa nenačíta) – používateľ ju skopíruje do dashboardu (finish_from_url).

    def google_client(self) -> tuple[str, str] | None:
        """(client_id, client_secret) – z backend/.env, inak z nastavení v aplikácii."""
        st = self.settings
        if st.google_client_id and st.google_client_secret:
            return st.google_client_id, st.google_client_secret.get_secret_value()
        with self.db.connect() as conn:
            rows = dict(
                conn.execute(
                    "SELECT key, value FROM settings WHERE key IN ('google_client_id', "
                    "'google_client_secret')"
                ).fetchall()
            )
        cid, sec = (
            rows.get("google_client_id"),
            self.secrets.decrypt(rows.get("google_client_secret", "")),
        )
        return (cid, sec) if cid and sec else None

    @property
    def google_client_source(self) -> str | None:
        st = self.settings
        if st.google_client_id and st.google_client_secret:
            return "env"
        return "app" if self.google_client() else None

    @property
    def google_configured(self) -> bool:
        return self.google_client() is not None

    def set_google_client(self, client_id: str, client_secret: str) -> None:
        if self.google_client_source == "env":
            raise CalendarError("Klient Google je nastavený v backend/.env – zmeňte ho tam")
        cid, sec = parse_client(client_id, client_secret)
        with self.db.connect() as conn:
            conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [("google_client_id", cid), ("google_client_secret", self.secrets.encrypt(sec))],
            )
        self._tokens.clear()

    def clear_google_client(self) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM settings WHERE key IN ('google_client_id', 'google_client_secret')"
            )
        self._tokens.clear()

    def _client_or_fail(self) -> tuple[str, str]:
        client = self.google_client()
        if client is None:
            raise CalendarError(
                "Google Kalendár nie je nastavený – zadajte Client ID a Client secret "
                "(Kalendár → Prepojené kalendáre)"
            )
        return client

    def google_auth_url(self, return_to: str = "") -> str:
        cid, _ = self._client_or_fail()
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if now - v[1] < PENDING_S}
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        self._pending[state] = (verifier, now, return_to)
        params = {
            "client_id": cid,
            "redirect_uri": self.settings.google_redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return str(httpx.URL(GOOGLE_AUTH, params=params))

    def pending_return(self, state: str) -> str:
        p = self._pending.get(state)
        return p[2] if p else ""

    def cancel_pending(self, state: str) -> None:
        self._pending.pop(state, None)

    async def finish_from_url(self, text: str) -> str:
        params = parse_callback(text)
        if params.get("error"):
            self.cancel_pending(params.get("state", ""))
            raise CalendarError(
                "Prihlásenie bolo zrušené"
                if params["error"] == "access_denied"
                else f"Google vrátil chybu {params['error'][:60]}"
            )
        return await self.google_finish(params["code"], params["state"])

    async def google_finish(self, code: str, state: str) -> str:
        pending = self._pending.pop(state, None)
        if pending is None or time.monotonic() - pending[1] > PENDING_S:
            raise CalendarError("Prihlásenie vypršalo alebo je neplatné – skúste znova")
        cid, sec = self._client_or_fail()
        async with self.client() as c:
            r = await c.post(
                GOOGLE_TOKEN,
                data={
                    "code": code,
                    "client_id": cid,
                    "client_secret": sec,
                    "redirect_uri": self.settings.google_redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": pending[0],
                },
            )
        if r.status_code != 200:
            err = _google_error(r)
            log.warning("Google OAuth: výmena kódu zlyhala (%s)", err)
            raise CalendarError(f"Google odmietol prihlásenie ({err})")
        tok = r.json()
        refresh = tok.get("refresh_token")
        if not refresh:
            raise CalendarError(
                "Google nevrátil obnovovací token – odoberte prístup v nastaveniach účtu Google a "
                "skúste znova"
            )
        sid = "g-" + uuid.uuid4().hex[:10]
        self._tokens[sid] = (
            tok["access_token"],
            time.monotonic() + int(tok.get("expires_in", 3600)) - 60,
        )
        cals = await self._google_get(sid, "/users/me/calendarList")
        items = cals.get("items", [])
        primary = next((i for i in items if i.get("primary")), None)
        account = (primary or {}).get("id", "Google účet")
        with self.db.connect() as conn:
            old = conn.execute(
                "SELECT id FROM calendar_sources WHERE kind = 'google' AND account = ?", (account,)
            ).fetchone()
            if old:  # opätovné prihlásenie toho istého účtu – nový token, výber kalendárov ostáva
                self._tokens[old["id"]] = self._tokens.pop(sid)
                sid = old["id"]
                conn.execute(
                    "UPDATE calendar_sources SET secret = ?, enabled = 1, last_error = NULL "
                    "WHERE id = ?",
                    (self.secrets.encrypt(refresh), sid),
                )
            else:
                conn.execute(
                    "INSERT INTO calendar_sources (id, kind, name, account, secret) VALUES (?, "
                    "'google', ?, ?, ?)",
                    (sid, "Google Kalendár", account, self.secrets.encrypt(refresh)),
                )
            self._store_calendars(conn, sid, items, new_selected_primary=not old)
        await self.sync_source(sid)
        return sid

    @staticmethod
    def _store_calendars(conn, sid: str, items: list[dict], new_selected_primary: bool) -> None:
        """Kalendáre účtu: nové pribudnú (vybraný iba hlavný), výber ostáva, zmazané zmiznú."""
        ids = {i["id"] for i in items if i.get("id")}
        if not ids:
            return
        conn.executemany(
            "INSERT INTO calendar_calendars (source_id, cal_id, name, color, selected) VALUES "
            "(?, ?, ?, ?, ?) ON CONFLICT(source_id, cal_id) DO UPDATE SET name = excluded.name, "
            "color = excluded.color",
            [
                (
                    sid,
                    i["id"],
                    (i.get("summaryOverride") or i.get("summary") or i["id"])[:120],
                    i.get("backgroundColor", ""),
                    int(bool(i.get("primary")) and new_selected_primary),
                )
                for i in items
                if i.get("id")
            ],
        )
        gone = [
            (sid, r["cal_id"])
            for r in conn.execute(
                "SELECT cal_id FROM calendar_calendars WHERE source_id = ?", (sid,)
            )
            if r["cal_id"] not in ids
        ]
        conn.executemany("DELETE FROM calendar_calendars WHERE source_id = ? AND cal_id = ?", gone)

    async def _access_token(self, sid: str) -> str:
        cached = self._tokens.get(sid)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT secret FROM calendar_sources WHERE id = ?", (sid,)
            ).fetchone()
        refresh = self.secrets.decrypt(row["secret"]) if row else None
        client = self.google_client()
        if not refresh or client is None:
            raise CalendarError("Prístup ku Google Kalendáru nie je nastavený")
        async with self.client() as c:
            r = await c.post(
                GOOGLE_TOKEN,
                data={
                    "client_id": client[0],
                    "client_secret": client[1],
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                },
            )
        if r.status_code != 200:
            err = _google_error(r)
            if err in ("invalid_grant", "invalid_client", "unauthorized_client"):
                raise CalendarError(
                    f"Prístup ku Google Kalendáru bol zrušený alebo vypršal ({err}) – "
                    "prihláste sa znova"
                )
            raise CalendarError(f"Google token nie je dostupný ({err})")
        tok = r.json()
        if tok.get("refresh_token") and tok["refresh_token"] != refresh:  # Google token vymenil
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE calendar_sources SET secret = ? WHERE id = ?",
                    (self.secrets.encrypt(tok["refresh_token"]), sid),
                )
        self._tokens[sid] = (
            tok["access_token"],
            time.monotonic() + int(tok.get("expires_in", 3600)) - 60,
        )
        return tok["access_token"]

    async def _google_get(self, sid: str, path: str, params: dict | None = None) -> dict:
        for attempt in (1, 2):
            token = await self._access_token(sid)
            async with self.client() as c:
                r = await c.get(
                    GOOGLE_API + path, params=params, headers={"Authorization": f"Bearer {token}"}
                )
            if r.status_code == 401 and attempt == 1:  # token zrušený pred vypršaním – nový
                self._tokens.pop(sid, None)
                continue
            if r.status_code in (401, 403):
                raise CalendarError(f"Google Kalendár odmietol prístup ({_google_error(r)})")
            r.raise_for_status()
            return r.json()
        raise CalendarError("Google Kalendár odmietol prístup")

    # --- iCal ----------------------------------------------------------------

    async def _fetch_ics(self, url: str) -> bytes:
        async with self.client() as c, c.stream("GET", url) as r:
            if r.status_code != 200:
                raise CalendarError(f"iCal adresa vrátila chybu {r.status_code}")
            data = b""
            async for chunk in r.aiter_bytes():
                data += chunk
                if len(data) > MAX_ICS_BYTES:
                    raise CalendarError("Kalendár je príliš veľký")
        return data

    async def add_ical(self, name: str, url: str) -> str:
        url = url.strip()
        if url.startswith("webcal://"):
            url = "https://" + url[len("webcal://") :]
        try:
            url = validate_stream_url(url)
        except RadioError as exc:
            raise CalendarError(str(exc)) from exc
        start, end = self._window()
        try:  # overenie pred uložením
            parse_ics(await self._fetch_ics(url), start, end, self.tz)
        except httpx.HTTPError as exc:
            raise CalendarError(f"iCal adresa je nedostupná ({exc.__class__.__name__})") from exc
        sid = "i-" + uuid.uuid4().hex[:10]
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO calendar_sources (id, kind, name, secret) VALUES (?, 'ical', ?, ?)",
                (sid, name.strip()[:120] or "iCal kalendár", self.secrets.encrypt(url)),
            )
            conn.execute(
                "INSERT INTO calendar_calendars (source_id, cal_id, name, selected) VALUES (?, "
                "'ical', ?, 1)",
                (sid, name.strip()[:120] or "iCal kalendár"),
            )
        await self.sync_source(sid)
        return sid

    # --- synchronizácia ----------------------------------------------------

    def _window(self) -> tuple[datetime, datetime]:
        now = datetime.now(self.tz).replace(hour=0, minute=0, second=0, microsecond=0)
        return now - timedelta(days=PAST_DAYS), now + timedelta(days=FUTURE_DAYS)

    async def sync_source(self, sid: str) -> None:
        with self.db.connect() as conn:
            src = conn.execute(
                "SELECT id, kind, secret FROM calendar_sources WHERE id = ? AND enabled = 1", (sid,)
            ).fetchone()
            cals = conn.execute(
                "SELECT cal_id FROM calendar_calendars WHERE source_id = ? AND selected = 1", (sid,)
            ).fetchall()
        if src is None:
            return
        start, end = self._window()
        events: list[tuple[str, dict]] = []
        error = None
        try:
            if src["kind"] == "ical":
                url = self.secrets.decrypt(src["secret"])
                if not url:
                    raise CalendarError("iCal adresu nemožno dešifrovať")
                events = [
                    ("ical", e) for e in parse_ics(await self._fetch_ics(url), start, end, self.tz)
                ]
            else:
                listing = await self._google_get(sid, "/users/me/calendarList")
                with self.db.connect() as conn:
                    self._store_calendars(
                        conn, sid, listing.get("items", []), new_selected_primary=False
                    )
                    cals = conn.execute(
                        "SELECT cal_id FROM calendar_calendars WHERE source_id = ? AND "
                        "selected = 1",
                        (sid,),
                    ).fetchall()
                for c in cals:
                    page = None
                    while True:
                        params = {
                            "singleEvents": "true",
                            "orderBy": "startTime",
                            "timeMin": start.isoformat(),
                            "timeMax": end.isoformat(),
                            "maxResults": "250",
                        }
                        if page:
                            params["pageToken"] = page
                        data = await self._google_get(
                            sid, f"/calendars/{quote(c['cal_id'], safe='')}/events", params
                        )
                        events += [
                            (c["cal_id"], e)
                            for e in (google_event(i, self.tz) for i in data.get("items", []))
                            if e
                        ]
                        page = data.get("nextPageToken")
                        if not page:
                            break
        except (httpx.HTTPError, CalendarError, ValueError, KeyError) as exc:
            error = (
                str(exc)
                if isinstance(exc, CalendarError)
                else f"Synchronizácia zlyhala ({exc.__class__.__name__})"
            )
            log.warning("Kalendár %s: %s", sid, error)
        now = datetime.now(self.tz).isoformat(timespec="seconds")
        with self.db.connect() as conn:
            if error is None:
                conn.execute("DELETE FROM calendar_events WHERE source_id = ?", (sid,))
                conn.executemany(
                    "INSERT OR REPLACE INTO calendar_events (source_id, cal_id, uid, title, "
                    "location, start, end, all_day) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            sid,
                            cal,
                            e["uid"],
                            e["title"],
                            e["location"],
                            e["start"],
                            e["end"],
                            int(e["all_day"]),
                        )
                        for cal, e in events
                    ],
                )
                conn.execute(
                    "UPDATE calendar_sources SET last_sync = ?, last_ok = ?, last_error = NULL "
                    "WHERE id = ?",
                    (now, now, sid),
                )
            else:
                conn.execute(
                    "UPDATE calendar_sources SET last_sync = ?, last_error = ? WHERE id = ?",
                    (now, error, sid),
                )

    async def sync_all(self) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            with self.db.connect() as conn:
                ids = [
                    r["id"]
                    for r in conn.execute("SELECT id FROM calendar_sources WHERE enabled = 1")
                ]
            for sid in ids:
                await self.sync_source(sid)

    async def run_forever(self) -> None:
        minutes = self.settings.calendar_sync_minutes
        while minutes > 0:
            try:
                await self.sync_all()
            except Exception:  # noqa: BLE001 – synchronizácia nesmie zhodiť server
                log.exception("Synchronizácia kalendárov zlyhala")
            await asyncio.sleep(minutes * 60)
