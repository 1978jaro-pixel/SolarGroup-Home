// Kontrola radaru zrážok (Playwright, Chromium) proti bežiacemu backendu s prístupom na internet.
//   SGH_URL=http://127.0.0.1:8080 SGH_USER=meno SGH_PASS=heslo node e2e/radar-check.mjs
// Overí: súvislú mapu (žiadna chybná dlaždica) pri priblížení 7–11, priehľadné radarové dlaždice,
// animáciu so skutočným časom snímok, najviac 2 vrstvy radaru v pamäti, uvoľnenie a výpadok siete.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";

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
const [W, H] = (process.env.SGH_SIZE ?? "1280x800").split("x").map(Number);
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "OK  " : "CHYBA"} ${name}${detail ? ` – ${detail}` : ""}`);
};
mkdirSync("e2e/out", { recursive: true });

const b = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await b.newContext({ viewport: { width: W, height: H }, hasTouch: true });
const p = await ctx.newPage();
const bad = [];
const radarTiles = [];
p.on("response", async (r) => {
  const u = r.url();
  if (u.includes("/api/weather/map/") && r.status() !== 200) bad.push(`${r.status()} ${u.replace(BASE, "")}`);
  if (u.includes("/api/weather/radar/") && u.endsWith(".png")) radarTiles.push({ u: u.replace(BASE, ""), s: r.status(), b: r.status() === 200 ? await r.body().catch(() => null) : null });
});
await p.goto(`${BASE}/login`);
await p.getByLabel("Používateľ").fill(USER);
await p.getByLabel("Heslo", { exact: true }).fill(PASS);
await p.getByRole("button", { name: "Prihlásiť sa" }).click();
await p.getByRole("heading", { name: "Môj domov" }).waitFor({ timeout: 8000 });
await p.goto(`${BASE}/pocasie/radar`);
await p.locator(".leaflet-container").waitFor({ timeout: 8000 });
await p.getByRole("button", { name: "Prehrať animáciu" }).waitFor({ timeout: 8000 });
await p.waitForTimeout(4000);

const tilesOk = async (tag) => {
  // dlaždice z OSM idú cez backend najviac po 2 súčasne – počkáme, kým sa načítajú (najviac 20 s)
  await p
    .waitForFunction(() => [...document.querySelectorAll(".wxr-base img.leaflet-tile")].every((t) => t.complete), null, { timeout: 20000 })
    .catch(() => undefined);
  const m = await p.evaluate(() => {
    const box = document.querySelector(".wxr-map").getBoundingClientRect();
    const base = [...document.querySelectorAll(".wxr-base img.leaflet-tile")].filter((t) => {
      const r = t.getBoundingClientRect();
      return r.right > box.left && r.left < box.right && r.bottom > box.top && r.top < box.bottom;
    });
    return { n: base.length, loaded: base.filter((t) => t.complete && t.naturalWidth > 0).length };
  });
  check(`${tag}: mapový podklad súvislý (všetky viditeľné dlaždice načítané)`, m.n > 0 && m.loaded === m.n, `${m.loaded}/${m.n}`);
};
await tilesOk("priblíženie 9");
await p.screenshot({ path: `e2e/out/radar-${W}x${H}.png` });
// priblíženie až po maximum a späť
for (let i = 0; i < 2; i++) {
  await p.getByRole("button", { name: "Priblížiť" }).tap();
  await p.waitForTimeout(2500);
}
await tilesOk("priblíženie 11");
for (let i = 0; i < 4; i++) {
  await p.getByRole("button", { name: "Oddialiť" }).tap();
  await p.waitForTimeout(2500);
}
await tilesOk("priblíženie 7");
await p.getByRole("button", { name: "Späť na Žilinu" }).tap();
await p.waitForTimeout(2500);
check("žiadna chybná mapová dlaždica (HTTP)", bad.length === 0, bad.slice(0, 5).join(", "));

const zooms = new Set(radarTiles.map((t) => t.u.split("/")[5]));
const okTiles = radarTiles.filter((t) => t.s === 200 && t.b);
const rgba = okTiles.filter((t) => t.b[25] === 6).length;
check("radar: dlaždice iba pri priblížení podporovanom RainViewer (≤ 7)", [...zooms].every((z) => Number(z) <= 7), [...zooms].join(","));
check("radar: dlaždice sú priehľadné PNG (RGBA)", okTiles.length > 0 && rgba === okTiles.length, `${rgba}/${okTiles.length}`);
const op = await p.evaluate(() => Math.max(...[...document.querySelectorAll(".wxr-radar")].map((l) => Number(getComputedStyle(l).opacity))));
check("radar: vrstva polopriehľadná nad mapou", op > 0.3 && op <= 0.7, `opacity ${op}`);

// animácia: čas snímky sa mení, v pamäti najviac 2 vrstvy radaru
const t0 = await p.locator(".wx-track__now").innerText();
await p.getByRole("button", { name: "Prehrať animáciu" }).tap();
const seen = new Set([t0]);
let maxLayers = 0;
for (let i = 0; i < 8; i++) {
  await p.waitForTimeout(700);
  seen.add(await p.locator(".wx-track__now").innerText());
  maxLayers = Math.max(maxLayers, await p.locator(".wxr-radar").count());
}
check("radar: animácia prechádza snímky so skutočným časom", seen.size >= 4, [...seen].map((s) => s.split("\n")[0]).join(" → "));
check("radar: v pamäti najviac 2 vrstvy radaru", maxLayers <= 2, `max ${maxLayers}`);
await p.getByRole("button", { name: "Zastaviť animáciu" }).tap();
const slider = p.getByRole("slider", { name: "Čas snímky radaru" });
await slider.fill("0");
await p.waitForTimeout(500);
check("radar: časová os sa dá posunúť ručne", (await p.locator(".wx-track__now").innerText()).includes("pred"));

// výpadok siete: zoznam snímok nedostupný → hlásenie, mapa ostáva
await p.route("**/api/weather/radar/frames", (r) => r.fulfill({ status: 503, json: { detail: "Radar je nedostupný (bez internetu?)" } }));
await p.reload();
await p.locator(".wx-rerr").waitFor({ timeout: 8000 });
check("výpadok: zobrazí hlásenie, nie vymyslené snímky", (await p.locator(".wx-rerr").innerText()).includes("nedostupný"));
await p.unroute("**/api/weather/radar/frames");
await p.getByRole("link", { name: "Späť: Počasie" }).tap();
await p.waitForURL("**/pocasie");
await p.waitForTimeout(500);
check("po odchode sa mapa uvoľní", (await p.locator(".leaflet-container").count()) === 0);
await b.close();
const failed = results.filter((r) => !r).length;
console.log(`\n${results.length - failed}/${results.length} kontrol prešlo`);
process.exit(failed ? 1 : 0);
