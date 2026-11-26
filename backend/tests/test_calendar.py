"""Kalendár: súkromná iCal adresa, Google OAuth 2.0 (simulované API), šifrovanie, offline stav."""

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.calendar_sync import parse_ics

from .conftest import CSRF, PASSWORD, make_client

TZ = ZoneInfo("Europe/Bratislava")
TODAY = datetime.now(TZ).date()
D = TODAY.strftime("%Y%m%d")

ICS = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//SK
BEGIN:VEVENT
UID:tyzdenne@test
DTSTART;TZID=Europe/Bratislava:{D}T180000
DTEND;TZID=Europe/Bratislava:{D}T190000
RRULE:FREQ=WEEKLY;COUNT=4
SUMMARY:Tréning
LOCATION:Žilina
END:VEVENT
BEGIN:VEVENT
UID:celodenna@test
DTSTART;VALUE=DATE:{D}
DTEND;VALUE=DATE:{(TODAY + timedelta(days=1)).strftime("%Y%m%d")}
SUMMARY:Meniny babky
END:VEVENT
END:VCALENDAR
""".encode()

SECRET_ICS = "https://calendar.google.com/calendar/ical/abc%40gmail.com/private-TAJNE/basic.ics"


def web(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.startswith(SECRET_ICS.split("%40")[0]):
        return httpx.Response(200, content=ICS, headers={"content-type": "text/calendar"})
    if url == "https://oauth2.googleapis.com/token":
        form = parse_qs(request.content.decode())
        if form["grant_type"] == ["authorization_code"]:
            assert form["code"] == ["kod-123"] and form["code_verifier"][0]
            return httpx.Response(
                200, json={"access_token": "AT", "expires_in": 3600, "refresh_token": "RT-TAJNE"}
            )
        return httpx.Response(200, json={"access_token": "AT2", "expires_in": 3600})
    if url.startswith("https://www.googleapis.com/calendar/v3/users/me/calendarList"):
        assert request.headers["authorization"] in ("Bearer AT", "Bearer AT2")
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "jaro@gmail.com",
                        "summary": "Jaro",
                        "primary": True,
                        "backgroundColor": "#1f7bff",
                    },
                    {"id": "sviatky", "summary": "Sviatky"},
                ]
            },
        )
    if "/calendars/jaro%40gmail.com/events" in url:
        start = datetime.now(TZ).replace(hour=9, minute=0, second=0, microsecond=0)
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "e1",
                        "summary": "Servis auta",
                        "start": {"dateTime": start.isoformat()},
                        "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
                    },
                    {"id": "e2", "status": "cancelled", "start": {"date": TODAY.isoformat()}},
                ]
            },
        )
    if "/calendars/sviatky/events" in url:
        return httpx.Response(200, json={"items": []})
    raise httpx.ConnectError("offline", request=request)


@pytest.fixture
def cal(tmp_path):
    with make_client(
        tmp_path,
        calendar_sync_minutes=0,
        google_client_id="cid.apps.googleusercontent.com",
        google_client_secret="sec",
        google_redirect_uri="http://testserver/api/calendar/google/callback",
    ) as c:
        assert (
            c.post(
                "/api/auth/setup", json={"username": "jaro", "password": PASSWORD}, headers=CSRF
            ).status_code
            == 200
        )
        c.app.state.calendar.transport = httpx.MockTransport(web)
        yield c


def window():
    return {"start": TODAY.isoformat(), "end": (TODAY + timedelta(days=30)).isoformat()}


def test_parse_ics_recurring_and_all_day():
    start = datetime.combine(TODAY, datetime.min.time(), TZ)
    ev = parse_ics(ICS, start, start + timedelta(days=30), TZ)
    trening = [e for e in ev if e["title"] == "Tréning"]
    assert len(trening) == 4  # opakovanie každý týždeň
    assert (
        trening[0]["start"].startswith(f"{TODAY.isoformat()}T18:00")
        and trening[0]["location"] == "Žilina"
    )
    allday = next(e for e in ev if e["all_day"])
    assert allday["start"] == TODAY.isoformat()


def test_ical_source_encrypted_and_events(cal, tmp_path):
    r = cal.post(
        "/api/calendar/ical",
        json={"name": "Rodina", "url": SECRET_ICS.replace("https://", "webcal://")},
        headers=CSRF,
    )
    assert r.status_code == 200, r.text
    ev = cal.get("/api/calendar/events", params=window()).json()
    assert ev["sources"] == 1 and ev["stale"] is False and ev["synced_at"]
    assert [e["title"] for e in ev["events"]][:2] == ["Meniny babky", "Tréning"]
    # tajná adresa nie je v databáze ani v API čitateľne
    raw = (tmp_path / "solargroup-home.sqlite3").read_bytes()
    assert b"private-TAJNE" not in raw
    assert "TAJNE" not in cal.get("/api/calendar/status").text
    assert oct((tmp_path / "secret.key").stat().st_mode & 0o777) == "0o600"


def test_invalid_ical_rejected(cal):
    r = cal.post(
        "/api/calendar/ical", json={"url": "https://offline.example.com/x.ics"}, headers=CSRF
    )
    assert r.status_code == 400
    r = cal.post("/api/calendar/ical", json={"url": "http://127.0.0.1/x.ics"}, headers=CSRF)
    assert r.status_code == 400


def test_offline_keeps_last_events_marked_stale(cal):
    cal.post("/api/calendar/ical", json={"name": "Rodina", "url": SECRET_ICS}, headers=CSRF)
    cal.app.state.calendar.transport = httpx.MockTransport(
        lambda req: (_ for _ in ()).throw(httpx.ConnectError("x", request=req))
    )
    asyncio.run(cal.app.state.calendar.sync_all())
    ev = cal.get("/api/calendar/events", params=window()).json()
    assert ev["stale"] is True and len(ev["events"]) == 5  # posledné uložené udalosti ostali
    st = cal.get("/api/calendar/status").json()["sources"][0]
    assert "zlyhala" in st["last_error"]


def test_google_oauth_flow(cal, tmp_path):
    r = cal.get("/api/calendar/google/start")
    assert r.status_code == 200
    url = urlparse(r.json()["url"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert q["scope"] == ["https://www.googleapis.com/auth/calendar.readonly"]  # iba čítanie
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
    # neplatný stav sa odmietne
    bad = cal.get(
        "/api/calendar/google/callback",
        params={"code": "kod-123", "state": "cudzi"},
        follow_redirects=False,
    )
    assert bad.status_code == 303 and "google=chyba" in bad.headers["location"]
    # návrat z accounts.google.com: prehliadač cookie so SameSite=Strict NEPOŠLE (pôvodná chyba)
    saved = dict(cal.cookies)
    cal.cookies.clear()
    ok = cal.get(
        "/api/calendar/google/callback",
        params={"code": "kod-123", "state": q["state"][0]},
        follow_redirects=False,
    )
    assert ok.status_code == 303, ok.text
    assert ok.headers["location"] == "http://testserver/kalendar?google=ok"
    # kód je jednorazový
    again = cal.get(
        "/api/calendar/google/callback",
        params={"code": "kod-123", "state": q["state"][0]},
        follow_redirects=False,
    )
    assert "google=chyba" in again.headers["location"]
    cal.cookies.update(saved)
    status = cal.get("/api/calendar/status").json()
    src = status["sources"][0]
    assert src["kind"] == "google" and src["account"] == "jaro@gmail.com"
    assert [(c["name"], c["selected"]) for c in src["calendars"]] == [
        ("Jaro", True),
        ("Sviatky", False),
    ]
    ev = cal.get("/api/calendar/events", params=window()).json()["events"]
    assert [e["title"] for e in ev] == ["Servis auta"]  # zrušená udalosť sa nezobrazí
    with sqlite3.connect(tmp_path / "solargroup-home.sqlite3") as c:
        secret = c.execute("SELECT secret FROM calendar_sources").fetchone()[0]
    assert "RT-TAJNE" not in secret and "RT-TAJNE" not in str(status)


def test_google_login_from_notebook_by_pasting_address(tmp_path):
    """Notebook: Google vráti prehliadač na 127.0.0.1 notebooku – adresa sa vloží do dashboardu."""
    with make_client(
        tmp_path, calendar_sync_minutes=0, google_client_id=CID, google_client_secret="s"
    ) as c:
        c.post("/api/auth/setup", json={"username": "jaro", "password": PASSWORD}, headers=CSRF)
        c.app.state.calendar.transport = httpx.MockTransport(web)
        st = c.get("/api/calendar/status").json()
        assert st["same_device"] is False  # predvolená adresa 127.0.0.1:8080 ≠ testserver
        r = c.get("/api/calendar/google/start")
        assert r.status_code == 200 and r.json()["same_device"] is False
        q = parse_qs(urlparse(r.json()["url"]).query)
        assert q["redirect_uri"] == ["http://127.0.0.1:8080/api/calendar/google/callback"]
        pasted = f"http://127.0.0.1:8080/api/calendar/google/callback?state={q['state'][0]}&code=kod-123&scope=x"
        bad = c.post(
            "/api/calendar/google/finish", json={"url": "http://127.0.0.1:8080/nic"}, headers=CSRF
        )
        assert bad.status_code == 400 and "celú adresu" in bad.json()["detail"]
        ok = c.post("/api/calendar/google/finish", json={"url": pasted}, headers=CSRF)
        assert ok.status_code == 200, ok.text
        ev = c.get("/api/calendar/events", params=window()).json()["events"]
        assert [e["title"] for e in ev] == ["Servis auta"]
        # zrušené prihlásenie
        r = c.get("/api/calendar/google/start")
        state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
        denied = c.post(
            "/api/calendar/google/finish",
            json={"url": f"http://127.0.0.1:8080/x?error=access_denied&state={state}"},
            headers=CSRF,
        )
        assert denied.status_code == 400 and "zrušené" in denied.json()["detail"]


CID = "123-abc.apps.googleusercontent.com"


def test_google_client_configured_in_app(tmp_path):
    with make_client(
        tmp_path,
        calendar_sync_minutes=0,
        google_redirect_uri="http://testserver/api/calendar/google/callback",
    ) as c:
        c.post("/api/auth/setup", json={"username": "jaro", "password": PASSWORD}, headers=CSRF)
        r = c.get("/api/calendar/google/start")
        assert r.status_code == 400 and "nie je nastavený" in r.json()["detail"]
        assert c.get("/api/calendar/status").json()["google_configured"] is False
        web_json = json.dumps({"web": {"client_id": CID, "client_secret": "x"}})
        r = c.put("/api/calendar/google/client", json={"client_id": web_json}, headers=CSRF)
        assert r.status_code == 400 and "Desktop app" in r.json()["detail"]
        r = c.put(
            "/api/calendar/google/client",
            json={"client_id": "zly-identifikator", "client_secret": "x"},
            headers=CSRF,
        )
        assert r.status_code == 400
        # celý stiahnutý JSON súbor klienta typu Desktop app
        js = json.dumps({"installed": {"client_id": CID, "client_secret": "GOCSPX-TAJNE"}})
        r = c.put("/api/calendar/google/client", json={"client_id": js}, headers=CSRF)
        assert r.status_code == 200, r.text
        st = c.get("/api/calendar/status")
        assert st.json()["google_configured"] is True and st.json()["google_client_source"] == "app"
        assert "GOCSPX" not in st.text
        assert b"GOCSPX-TAJNE" not in (tmp_path / "solargroup-home.sqlite3").read_bytes()
        assert c.get("/api/calendar/google/start").status_code == 200
        assert c.delete("/api/calendar/google/client", headers=CSRF).status_code == 200
        assert c.get("/api/calendar/status").json()["google_configured"] is False
    with make_client(
        tmp_path, calendar_sync_minutes=0, google_client_id=CID, google_client_secret="s"
    ) as c:
        c.post("/api/auth/login", json={"username": "jaro", "password": PASSWORD}, headers=CSRF)
        assert c.get("/api/calendar/status").json()["google_client_source"] == "env"
        r = c.put(
            "/api/calendar/google/client",
            json={"client_id": CID, "client_secret": "x"},
            headers=CSRF,
        )
        assert r.status_code == 400 and "backend/.env" in r.json()["detail"]


def _login_google(c) -> None:
    state = parse_qs(urlparse(c.get("/api/calendar/google/start").json()["url"]).query)["state"][0]
    r = c.get(
        "/api/calendar/google/callback",
        params={"code": "kod-123", "state": state},
        follow_redirects=False,
    )
    assert "google=ok" in r.headers["location"], r.headers["location"]


def test_google_relogin_refresh_and_revoked_token(cal):
    _login_google(cal)
    src = cal.get("/api/calendar/status").json()["sources"][0]
    sid = src["id"]
    r = cal.patch(
        f"/api/calendar/sources/{sid}/calendars",
        json={"cal_id": "sviatky", "selected": True},
        headers=CSRF,
    )
    assert r.status_code == 200
    _login_google(
        cal
    )  # opätovné prihlásenie toho istého účtu: bez duplicitného zdroja, výber ostáva
    st = cal.get("/api/calendar/status").json()["sources"]
    assert len(st) == 1 and st[0]["id"] == sid
    assert [c["selected"] for c in st[0]["calendars"]] == [True, True]
    svc = cal.app.state.calendar
    svc._tokens.clear()  # access token vypršal → obnova cez refresh token (AT2)
    asyncio.run(svc.sync_all())
    st = cal.get("/api/calendar/status").json()["sources"][0]
    assert st["last_error"] is None and st["last_ok"]

    def revoked(req: httpx.Request) -> httpx.Response:
        if str(req.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(400, json={"error": "invalid_grant"})
        return web(req)

    svc.transport = httpx.MockTransport(revoked)
    svc._tokens.clear()
    asyncio.run(svc.sync_all())
    st = cal.get("/api/calendar/status").json()["sources"][0]
    assert "invalid_grant" in st["last_error"] and "prihláste sa znova" in st["last_error"]
    ev = cal.get("/api/calendar/events", params=window()).json()
    assert ev["stale"] is True and [e["title"] for e in ev["events"]] == ["Servis auta"]


def test_calendar_requires_login(client):
    assert client.get("/api/calendar/status").status_code == 401
