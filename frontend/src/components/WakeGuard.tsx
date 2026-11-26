import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { isKiosk } from "../utils/kiosk";

/**
 * Ochrana prvého dotyku po uspaní displeja (Raspberry Pi: swayidle + wlopm v ~/.config/labwc/autostart).
 *
 * `wlopm --off` vypne iba obraz – compositor labwc dotyk ďalej doručuje do Chromia, takže prvý dotyk
 * na zhasnutom displeji by zároveň stlačil tlačidlo pod prstom. Systémové uspávanie nedáva aplikácii
 * žiadny signál, preto aplikácia meria nečinnosť sama, rovnako ako swayidle (každý dotyk na celej
 * obrazovke prichádza aj do Chromia na celú obrazovku): o sekundu skôr, než swayidle displej vypne,
 * sa nad aplikáciu položí neviditeľná vrstva.
 *
 * Prvý dotyk (celé gesto: pointerdown → pohyb → pointerup, aj emulované mouse/click udalosti)
 * zachytí a zahodí, prepne na Môj domov a vrstvu odstráni až {@link RELEASE_MS} ms po zdvihnutí
 * posledného prsta. Ďalší dotyk v tomto čase sa tiež zahodí (napr. opakované ťuknutie, kým sa obraz
 * rozsvieti) – normálne ovládanie umožní až nasledujúci samostatný dotyk. Navigácia je v rámci
 * aplikácie (bez načítania stránky), takže prihlásenie, rádio a spojenia na pozadí bežia ďalej.
 *
 * Nastavuje sa v Nastaveniach → Tento displej; predvolene zapnuté (30 s) iba na displeji zariadenia
 * (kiosk alebo adresa 127.0.0.1/localhost), na notebooku a mobile vypnuté.
 */

const KEY = "sgh.wakeguard.seconds";
export const DEFAULT_SECONDS = 30; // = swayidle -w timeout 30 v autostarte labwc
export const ARM_EARLY_MS = 1000; // rezerva: vrstva je vždy na mieste skôr, než displej zhasne
export const RELEASE_MS = 700; // po zdvihnutí prsta – pohltí aj oneskorený click a druhé ťuknutie
const STUCK_MS = 8000; // poistka, ak by sa ukončenie gesta stratilo

const START = ["pointerdown", "touchstart", "keydown", "wheel"] as const;
const END = ["pointerup", "pointercancel", "touchend", "touchcancel", "keyup"] as const;
const SWALLOW = [
  ...START,
  ...END,
  "pointermove",
  "touchmove",
  "mousedown",
  "mouseup",
  "mousemove",
  "click",
  "dblclick",
  "auxclick",
  "contextmenu",
] as const;
const ACTIVITY = ["pointerdown", "pointermove", "touchstart", "keydown", "wheel"] as const;

function onDeviceDisplay(): boolean {
  const h = window.location.hostname;
  return isKiosk() || h === "127.0.0.1" || h === "localhost" || h === "[::1]";
}

export function getWakeGuardSeconds(): number {
  try {
    const v = window.localStorage.getItem(KEY);
    if (v !== null) return Math.max(0, Number(v) || 0);
  } catch {
    /* úložisko nedostupné */
  }
  return onDeviceDisplay() ? DEFAULT_SECONDS : 0;
}

export function setWakeGuardSeconds(s: number): void {
  try {
    window.localStorage.setItem(KEY, String(Math.max(0, s)));
  } catch {
    /* úložisko nedostupné */
  }
  window.dispatchEvent(new Event("sgh-wakeguard"));
}

type Phase = "off" | "armed" | "waking" | "releasing";

export function WakeGuard() {
  const navigate = useNavigate();
  const [seconds, setSeconds] = useState(getWakeGuardSeconds);
  const [phase, setPhaseState] = useState<Phase>("off");
  const phaseRef = useRef<Phase>("off");
  const navRef = useRef(navigate);
  navRef.current = navigate;

  useEffect(() => {
    const update = () => setSeconds(getWakeGuardSeconds());
    window.addEventListener("sgh-wakeguard", update);
    return () => window.removeEventListener("sgh-wakeguard", update);
  }, []);

  useEffect(() => {
    if (!seconds) return;
    const delay = Math.max(1000, seconds * 1000 - ARM_EARLY_MS);
    let last = performance.now();
    let idleTimer: number | undefined;
    let releaseTimer: number | undefined;
    let stuckTimer: number | undefined;
    const pointers = new Set<number>();

    const setPhase = (p: Phase) => {
      phaseRef.current = p;
      setPhaseState(p);
      // kým displej spí, nič sa zbytočne neanimuje (šetrí Pi)
      document.documentElement.classList.toggle("display-asleep", p === "armed");
    };
    const scheduleIdle = () => {
      window.clearTimeout(idleTimer);
      idleTimer = window.setTimeout(checkIdle, Math.max(50, last + delay - performance.now()));
    };
    const checkIdle = () => {
      if (phaseRef.current !== "off") return;
      if (performance.now() - last >= delay) setPhase("armed");
      else scheduleIdle();
    };
    const activity = () => {
      last = performance.now();
    };
    const release = () => {
      window.clearTimeout(stuckTimer);
      window.clearTimeout(releaseTimer);
      setPhase("releasing");
      releaseTimer = window.setTimeout(() => {
        pointers.clear();
        setPhase("off");
        last = performance.now();
        scheduleIdle();
      }, RELEASE_MS);
    };
    const wake = () => {
      setPhase("waking");
      window.dispatchEvent(new Event("sgh-wake")); // napr. šetrič obrazovky sa zavrie
      (document.activeElement as HTMLElement | null)?.blur?.(); // zavrie dotykovú klávesnicu
      navRef.current("/");
      window.clearTimeout(stuckTimer);
      stuckTimer = window.setTimeout(release, STUCK_MS);
    };

    const swallow = (e: Event) => {
      const p = phaseRef.current;
      if (p === "off") return;
      if (e.cancelable) e.preventDefault(); // na touchstart/touchend potlačí aj emulované mouse/click
      e.stopImmediatePropagation();
      const t = e.type;
      if (t === "pointerdown") pointers.add((e as PointerEvent).pointerId);
      if (t === "pointerup" || t === "pointercancel") pointers.delete((e as PointerEvent).pointerId);
      if ((START as readonly string[]).includes(t)) {
        if (p === "armed") wake();
        else if (p === "releasing") {
          window.clearTimeout(releaseTimer);
          setPhase("waking");
          window.clearTimeout(stuckTimer);
          stuckTimer = window.setTimeout(release, STUCK_MS);
        }
        return;
      }
      if ((END as readonly string[]).includes(t) && phaseRef.current === "waking") {
        const touches = (e as TouchEvent).touches;
        const fingersDown = t.startsWith("touch") ? (touches?.length ?? 0) > 0 : pointers.size > 0;
        if (!fingersDown) release();
      }
    };

    // capture na window: zachytí udalosť skôr než React aj akékoľvek tlačidlo
    SWALLOW.forEach((t) => window.addEventListener(t, swallow, { capture: true, passive: false }));
    ACTIVITY.forEach((t) => window.addEventListener(t, activity, { capture: true, passive: true }));
    scheduleIdle();
    return () => {
      SWALLOW.forEach((t) => window.removeEventListener(t, swallow, { capture: true }));
      ACTIVITY.forEach((t) => window.removeEventListener(t, activity, { capture: true }));
      window.clearTimeout(idleTimer);
      window.clearTimeout(releaseTimer);
      window.clearTimeout(stuckTimer);
      phaseRef.current = "off";
      setPhaseState("off");
      document.documentElement.classList.remove("display-asleep");
    };
  }, [seconds]);

  if (phase === "off") return null;
  // neviditeľná vrstva nad všetkým – cieľom dotyku nikdy nie je tlačidlo
  return <div className="wake-guard" data-phase={phase} aria-hidden="true" />;
}
