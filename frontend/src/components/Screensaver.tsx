import { useEffect, useRef, useState } from "react";
import { RELEASE_MS } from "./WakeGuard";

/**
 * Voliteľný šetrič obrazovky v aplikácii (predvolene VYPNUTÝ).
 *
 * Po nastavenej dobe nečinnosti prekryje obrazovku čiernou plochou. HDMI výstup sa nevypína,
 * takže obraz sa vždy obnoví prvým dotykom – na rozdiel od DPMS (wlopm/swayidle), pri ktorom
 * sa displej na Raspberry Pi nemusel prebudiť. Prvý dotyk iba zobudí obrazovku, nič nestlačí.
 * Podsvietenie HDMI displeja zostáva zapnuté (displej Waveshare ho cez HDMI neovláda).
 */

const KEY = "sgh.screensaver.minutes";
const EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

export function getSaverMinutes(): number {
  try {
    return Number(window.localStorage.getItem(KEY) ?? 0) || 0;
  } catch {
    return 0;
  }
}

export function setSaverMinutes(m: number): void {
  try {
    if (m > 0) window.localStorage.setItem(KEY, String(m));
    else window.localStorage.removeItem(KEY);
  } catch {
    /* úložisko nedostupné */
  }
  window.dispatchEvent(new Event("sgh-screensaver"));
}

export function Screensaver() {
  const [minutes, setMinutes] = useState(getSaverMinutes);
  const [active, setActive] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    const update = () => setMinutes(getSaverMinutes());
    const woke = () => setActive(false); // prebudenie displeja (WakeGuard) – dotyk už bol pohltený
    window.addEventListener("sgh-screensaver", update);
    window.addEventListener("sgh-wake", woke);
    return () => {
      window.removeEventListener("sgh-screensaver", update);
      window.removeEventListener("sgh-wake", woke);
    };
  }, []);

  // počas šetriča (čierna obrazovka) sa pozastavia všetky animácie – Pi nevykresľuje to, čo nie je vidieť
  useEffect(() => {
    document.documentElement.classList.toggle("saver-on", active);
    return () => document.documentElement.classList.remove("saver-on");
  }, [active]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (!minutes) {
      setActive(false);
      return;
    }
    const arm = () => {
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setActive(true), minutes * 60_000);
    };
    arm();
    EVENTS.forEach((e) => window.addEventListener(e, arm, { passive: true, capture: true }));
    return () => {
      window.clearTimeout(timer.current);
      EVENTS.forEach((e) => window.removeEventListener(e, arm, { capture: true }));
    };
  }, [minutes]);

  if (!active) return null;
  return (
    <div
      className="screensaver"
      role="button"
      aria-label="Zobudiť obrazovku"
      tabIndex={-1}
      // čierna plocha zmizne až po skončení dotyku (+ rezerva), inak by emulovaný click
      // po zdvihnutí prsta stlačil tlačidlo, ktoré sa medzitým objavilo pod prstom
      onPointerDown={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
      onPointerUp={(e) => {
        e.stopPropagation();
        window.setTimeout(() => setActive(false), RELEASE_MS);
      }}
      onPointerCancel={() => window.setTimeout(() => setActive(false), RELEASE_MS)}
      onClick={(e) => e.stopPropagation()}
    />
  );
}
