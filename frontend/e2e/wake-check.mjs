// Kontrola prebudenia uspaného displeja (Playwright, Chromium, skutočné dotykové udalosti).
//   SGH_URL=http://127.0.0.1:8080 SGH_USER=meno SGH_PASS=heslo SGH_WAKE_S=3 node e2e/wake-check.mjs
// SGH_WAKE_S skráti čas uspávania pre test (predvolene 30 s ako swayidle v autostarte).
// Overí: pred uspaním dotyk ovláda; vrstva je na mieste pred uspaním; prvý dotyk (aj dlhý s posunom)
// nič nestlačí a otvorí Môj domov; opakované ťuknutie počas prebúdzania sa pohltí; prihlásenie ostane;
// ďalší samostatný dotyk ovláda normálne.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
let chromium;
try {
  ({ chromium } = require("playwright"));
} catch {
  console.error("Chýba balík 'playwright' (npm i -D playwright alebo globálna inštalácia).");
  process.exit(2);
}
const BASE = process.env.SGH_URL ?? "http://127.0.0.1:8080";
const USER = process.env.SGH_USER ?? "jaro";
const PASS = process.env.SGH_PASS ?? "velmi-tajne-heslo";
const sec = Number(process.env.SGH_WAKE_S ?? 30);
const b = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await b.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true });
const p = await ctx.newPage();
await p.goto(BASE + "/?kiosk=1");
await p.evaluate(async ([username, password]) => {
  const h = { "Content-Type": "application/json", "X-SGH-Request": "1" };
  const body = JSON.stringify({ username, password });
  const r = await fetch("/api/auth/login", { method: "POST", headers: h, body });
  if (!r.ok) await fetch("/api/auth/setup", { method: "POST", headers: h, body }); // prázdna testovacia DB
}, [USER, PASS]);
if (sec !== 30) await p.evaluate((s) => localStorage.setItem("sgh.wakeguard.seconds", String(s)), sec);
await p.goto(BASE + "/svetla");
const sw = p.getByRole("switch").first();
await sw.waitFor();
await p.evaluate(() => { window.__clicks = 0; document.addEventListener("click", (e) => { if (e.target.closest("button,a,[role=switch]")) window.__clicks++; }); });
const box = await sw.boundingBox();
const x = box.x + box.width / 2, y = box.y + box.height / 2;
const state = () => sw.getAttribute("aria-checked");
const res = [];
const check = (name, ok, info = "") => { res.push(ok); console.log(`${ok ? "✔" : "✘"} ${name} ${info}`); };

const s0 = await state();
await p.touchscreen.tap(x, y);           // displej svieti – normálne ovládanie
await p.waitForTimeout(300);
const s1 = await state();
check("pred uspaním dotyk prepne vypínač", s1 !== s0, `${s0}→${s1}`);
const t0 = Date.now();
await p.locator(".wake-guard").waitFor({ state: "attached", timeout: sec * 1000 + 3000 });
const armedAfter = (Date.now() - t0) / 1000;
check("vrstva sa položí pred uspaním", armedAfter < sec, `po ${armedAfter.toFixed(1)} s (swayidle ${sec} s)`);
await p.waitForTimeout(1500);           // displej „vypnutý“
const clicksBefore = await p.evaluate(() => window.__clicks);
await p.touchscreen.tap(x, y);           // prvý dotyk na zhasnutom displeji
await p.waitForTimeout(100);
check("prvý dotyk nestlačil nič", (await p.evaluate(() => window.__clicks)) === clicksBefore);
check("prvý dotyk otvoril Môj domov", new URL(p.url()).pathname === "/", p.url());
await p.touchscreen.tap(640, 400);       // opakované ťuknutie hneď po prebudení
await p.waitForTimeout(100);
check("opakované ťuknutie počas prebúdzania pohltené", (await p.evaluate(() => window.__clicks)) === clicksBefore);
await p.waitForTimeout(900);
check("vrstva po prebudení zmizla", (await p.locator(".wake-guard").count()) === 0);
// prihlásenie ostalo, ďalší samostatný dotyk normálne ovláda
const me = await p.evaluate(async () => (await (await fetch("/api/auth/status")).json()).user?.username ?? null);
check("prihlásenie zachované", me === USER, String(me));
await p.goto(BASE + "/svetla");
await sw.waitFor();
const s2 = await state();
await p.touchscreen.tap(x, y);
await p.waitForTimeout(300);
check("ďalší dotyk normálne ovláda", (await state()) !== s2);
// dlhé gesto s posunom prsta (CDP)
const cdp = await ctx.newCDPSession(p);
await p.locator(".wake-guard").waitFor({ state: "attached", timeout: sec * 1000 + 3000 });
const s3 = await state();
await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
await p.waitForTimeout(1200);
await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x + 3, y: y + 2 }] });
await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
await p.waitForTimeout(1000);
check("dlhý dotyk s posunom nič nestlačil", new URL(p.url()).pathname === "/" , p.url());
await p.goto(BASE + "/svetla"); await sw.waitFor();
check("stav vypínača po dlhom dotyku nezmenený", (await state()) === s3);
await b.close();
console.log(res.every(Boolean) ? `OK ${res.length}/${res.length}` : "ZLYHANIE");
process.exit(res.every(Boolean) ? 0 : 1);
