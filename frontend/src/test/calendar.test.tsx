import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { CalendarEvent } from "../api/types";
import { CalendarCard, CalendarPage, eventsOn } from "../pages/Calendar";
import { easterSunday, holidayOn, holidaysOf, ymd } from "../utils/holidays";

const today = new Date();
// udalosť o chvíľu (5–10 min) v miestnom čase s posunom – rovnaký tvar ako z backendu („…T21:30:00+01:00“);
// test nesmie závisieť od dennej hodiny ani od časového pásma, v ktorom beží
const localIso = (d: Date) => {
  const off = -d.getTimezoneOffset();
  const p = (n: number) => String(Math.trunc(Math.abs(n))).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00${off >= 0 ? "+" : "-"}${p(off / 60)}:${p(off % 60)}`;
};
const SOON = localIso(new Date(Date.now() + 5 * 60_000));
const SOON_END = localIso(new Date(Date.now() + 10 * 60_000));
const EV = (p: Partial<CalendarEvent>): CalendarEvent => ({
  source_id: "s1",
  cal_id: "c1",
  uid: "u1",
  title: "Servis auta",
  location: "",
  start: SOON,
  end: SOON_END,
  all_day: false,
  color: "#1f7bff",
  calendar: "Jaro",
  ...p,
});

let events: { events: CalendarEvent[]; sources: number; synced_at: string | null; stale: boolean };
let calls: { method: string; path: string; body?: unknown }[] = [];
let status: Record<string, unknown> = {};

beforeEach(() => {
  calls = [];
  status = {};
  events = { events: [EV({})], sources: 1, synced_at: new Date().toISOString(), stale: false };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      const method = init?.method ?? "GET";
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      let body: unknown = { ok: true };
      if (path.startsWith("/api/calendar/events")) body = events;
      if (path === "/api/calendar/status")
        body = {
          google_configured: false,
          google_login_host: "http://127.0.0.1:8080",
          sync_minutes: 10,
          sources: [{ id: "s1", kind: "ical", name: "Rodina", account: "", enabled: true, last_sync: null, last_ok: null, last_error: "", calendars: [] }],
          ...status,
        };
      if (path === "/api/calendar/google/start") body = { url: "https://accounts.google.com/o/oauth2/v2/auth?x=1", same_device: false };
      return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("Slovenské sviatky", () => {
  it("Veľká noc a pohyblivé sviatky", () => {
    expect(ymd(easterSunday(2025))).toBe("2025-04-20");
    expect(ymd(easterSunday(2026))).toBe("2026-04-05");
    const h = holidaysOf(2026);
    expect(h.get("2026-04-03")?.name).toBe("Veľký piatok");
    expect(h.get("2026-04-06")?.name).toBe("Veľkonočný pondelok");
    expect(holidayOn(new Date(2026, 7, 29))?.name).toMatch(/povstania/);
    expect(holidayOn(new Date(2026, 7, 28))).toBeUndefined();
  });

  it("celodenná udalosť nepresahuje do nasledujúceho dňa", () => {
    const e = EV({ all_day: true, start: "2026-05-04", end: "2026-05-05" });
    expect(eventsOn([e], new Date(2026, 4, 4))).toHaveLength(1);
    expect(eventsOn([e], new Date(2026, 4, 5))).toHaveLength(0);
  });
});

describe("Kalendár", () => {
  it("karta ukáže dátum, meniny a najbližšiu udalosť", async () => {
    render(
      <MemoryRouter>
        <CalendarCard />
      </MemoryRouter>,
    );
    expect(screen.getByText(String(today.getDate()))).toBeInTheDocument();
    expect(screen.getByText(/Meniny|meniny nikto/)).toBeInTheDocument();
    expect(await screen.findByText(/Servis auta/)).toBeInTheDocument();
  });

  it("bez internetu: ostanú posledné udalosti s označením nesynchronizované", async () => {
    events = { ...events, stale: true };
    render(
      <MemoryRouter>
        <CalendarCard />
      </MemoryRouter>,
    );
    expect(await screen.findByText("nesynchronizované")).toBeInTheDocument();
    expect(screen.getByText(/Servis auta/)).toBeInTheDocument();
  });

  it("detail: zobrazenia, zdroje a pridanie iCal adresy", async () => {
    render(
      <MemoryRouter initialEntries={["/kalendar?google=ok"]}>
        <CalendarPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Servis auta")).toBeInTheDocument();
    expect(screen.getByText("Google Kalendár je prepojený.")).toBeInTheDocument();
    expect(await screen.findByText("Rodina")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Pripojiť Google Kalendár/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: "Mesiac" }));
    expect(await screen.findByRole("grid")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText(/basic\.ics/), { target: { value: "https://calendar.google.com/x/basic.ics" } });
    fireEvent.click(screen.getByRole("button", { name: /Pridať iCal kalendár/ }));
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/api/calendar/ical", body: { name: "Môj kalendár", url: "https://calendar.google.com/x/basic.ics" } }));
  });
});

describe("Google Kalendár – nastavenie v dashboarde", () => {
  it("uloží klienta Google zadaného v dashboarde", async () => {
    render(
      <MemoryRouter initialEntries={["/kalendar"]}>
        <CalendarPage />
      </MemoryRouter>,
    );
    fireEvent.change(await screen.findByPlaceholderText(/apps\.googleusercontent\.com/), { target: { value: "1-a.apps.googleusercontent.com" } });
    fireEvent.change(screen.getByPlaceholderText(/GOCSPX/), { target: { value: "GOCSPX-x" } });
    fireEvent.click(screen.getByRole("button", { name: /Uložiť klienta Google/ }));
    await waitFor(() =>
      expect(calls).toContainEqual({ method: "PUT", path: "/api/calendar/google/client", body: { client_id: "1-a.apps.googleusercontent.com", client_secret: "GOCSPX-x" } }),
    );
  });

  it("z notebooku: Google v novej karte, potom vloženie adresy a dokončenie", async () => {
    status = { google_configured: true, google_client_source: "app", google_client_id: "1-a…", same_device: false };
    const open = vi.fn();
    vi.stubGlobal("open", open);
    render(
      <MemoryRouter initialEntries={["/kalendar"]}>
        <CalendarPage />
      </MemoryRouter>,
    );
    const btn = await screen.findByRole("button", { name: /Pripojiť Google Kalendár/ });
    await waitFor(() => expect(btn).toBeEnabled());
    fireEvent.click(btn);
    const input = await screen.findByPlaceholderText(/callback\?state/);
    expect(open).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/v2/auth?x=1", "_blank", "noopener");
    const back = "http://127.0.0.1:8080/api/calendar/google/callback?state=s&code=c";
    fireEvent.change(input, { target: { value: back } });
    fireEvent.click(screen.getByRole("button", { name: /Dokončiť prepojenie/ }));
    await waitFor(() => expect(calls).toContainEqual({ method: "POST", path: "/api/calendar/google/finish", body: { url: back } }));
    expect(await screen.findByText("Google Kalendár je prepojený.")).toBeInTheDocument();
  });
});
