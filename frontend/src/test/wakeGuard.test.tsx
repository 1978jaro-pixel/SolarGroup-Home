import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { getWakeGuardSeconds, RELEASE_MS, setWakeGuardSeconds, WakeGuard } from "../components/WakeGuard";

let clicks = 0;

function Where() {
  return <output data-testid="path">{useLocation().pathname}</output>;
}

function setup() {
  clicks = 0;
  render(
    <MemoryRouter initialEntries={["/svetla"]}>
      <WakeGuard />
      <Where />
      <Routes>
        <Route path="/" element={<p>Môj domov</p>} />
        <Route
          path="/svetla"
          element={
            <button type="button" onClick={() => clicks++}>
              Zapnúť svetlo
            </button>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

/** Celé dotykové gesto tak, ako ho Chromium doručí na Raspberry Pi (pointer + touch + emulovaný mouse/click). */
function tap(el: Element) {
  fireEvent.pointerDown(el);
  fireEvent.touchStart(el, { touches: [{ clientX: 10, clientY: 10 }] });
  fireEvent.pointerUp(el);
  fireEvent.touchEnd(el, { touches: [] });
  fireEvent.mouseDown(el);
  fireEvent.mouseUp(el);
  fireEvent.click(el);
}

const guard = () => document.querySelector(".wake-guard");

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date", "performance"] });
  window.localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  window.localStorage.clear();
});

describe("Prebudenie displeja (WakeGuard)", () => {
  it("predvolene zapnuté na displeji zariadenia (localhost/kiosk), dá sa vypnúť", () => {
    expect(getWakeGuardSeconds()).toBe(30); // jsdom beží na http://localhost
    setWakeGuardSeconds(0);
    expect(getWakeGuardSeconds()).toBe(0);
  });

  it("pred uspaním funguje dotyk normálne", () => {
    setWakeGuardSeconds(30);
    setup();
    act(() => void vi.advanceTimersByTime(20_000));
    tap(screen.getByRole("button", { name: "Zapnúť svetlo" }));
    expect(clicks).toBe(1);
    // dotyk = aktivita: ďalších 20 s (spolu 40 s od štartu) sa displej neuspí
    act(() => void vi.advanceTimersByTime(20_000));
    expect(guard()).toBeNull();
  });

  it("prvý dotyk na uspanom displeji iba zobudí a otvorí Môj domov, až ďalší dotyk ovláda", () => {
    setWakeGuardSeconds(30);
    setup();
    act(() => void vi.advanceTimersByTime(29_100)); // sekundu pred swayidle (30 s)
    expect(guard()).not.toBeNull();
    expect(document.documentElement).toHaveClass("display-asleep");

    const btn = screen.getByRole("button", { name: "Zapnúť svetlo" });
    act(() => tap(btn));
    expect(clicks).toBe(0); // tlačidlo pod prstom sa nestlačilo
    expect(screen.getByTestId("path")).toHaveTextContent(/^\/$/);
    expect(screen.getByText("Môj domov")).toBeInTheDocument();
    expect(guard()).not.toBeNull(); // vrstva ostáva aj chvíľu po zdvihnutí prsta

    // opakované ťuknutie hneď po prvom (obraz sa ešte rozsvecuje) sa tiež pohltí
    act(() => void vi.advanceTimersByTime(RELEASE_MS - 100));
    act(() => tap(screen.getByText("Môj domov")));
    expect(guard()).not.toBeNull();
    act(() => void vi.advanceTimersByTime(RELEASE_MS + 50));
    expect(guard()).toBeNull();
    expect(document.documentElement).not.toHaveClass("display-asleep");
  });

  it("dlhé gesto (prst na displeji) – vrstva ostáva, kým sa prst nezdvihne", () => {
    setWakeGuardSeconds(30);
    setup();
    act(() => void vi.advanceTimersByTime(29_500));
    const btn = screen.getByRole("button", { name: "Zapnúť svetlo" });
    act(() => {
      fireEvent.pointerDown(btn);
      fireEvent.touchStart(btn, { touches: [{ clientX: 1, clientY: 1 }] });
    });
    act(() => void vi.advanceTimersByTime(3000));
    expect(guard()).not.toBeNull();
    act(() => {
      fireEvent.pointerMove(document.body);
      fireEvent.pointerUp(document.body);
      fireEvent.touchEnd(document.body, { touches: [] });
      fireEvent.click(document.body);
    });
    act(() => void vi.advanceTimersByTime(RELEASE_MS + 50));
    expect(guard()).toBeNull();
    expect(clicks).toBe(0);
  });

  it("vypnuté – žiadna vrstva", () => {
    setWakeGuardSeconds(0);
    setup();
    act(() => void vi.advanceTimersByTime(120_000));
    expect(guard()).toBeNull();
    tap(screen.getByRole("button", { name: "Zapnúť svetlo" }));
    expect(clicks).toBe(1);
  });
});
