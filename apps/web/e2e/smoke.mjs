// End-to-end browser run of the web app: the login, each page, and one scenario from the first message to
// its PDF report and its playback on the map.
//
// Prerequisites: the API on :8000 with the demo accounts, and the web app on :3000.
// Usage: node e2e/smoke.mjs [outDir]
// Writes one screenshot per step to outDir (default ./e2e/out) and exits non-zero on failure.
import fs from "node:fs";
import { createRequire } from "node:module";

// Resolved with require() so a globally installed Playwright also works (npm i -D playwright otherwise).
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.GRIDEYE_WEB_URL || "http://localhost:3000";
const EMAIL = process.env.GRIDEYE_DEMO_EMAIL || "pieter.claes@grideye.demo";
const PASSWORD = process.env.GRIDEYE_DEMO_PASSWORD || "grideye-demo";
const OUT = process.argv[2] || "e2e/out";
fs.mkdirSync(OUT, { recursive: true });

const failures = [];
let step = 0;

function check(ok, text) {
  console.log(`${ok ? "✓" : "✗"} ${text}`);
  if (!ok) failures.push(text);
}

async function shot(page, name) {
  step += 1;
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/${String(step).padStart(2, "0")}-${name}.png` });
}

/** No page may scroll sideways, on a phone or on a desktop. */
async function fits(page, name) {
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  check(over <= 0, `${name}: no sideways scroll`);
}

const PAGES = [
  ["live-map", "/monitoring/live-grid-map", null],
  ["signals", "/monitoring/signals", "Signals"],
  ["events", "/monitoring/events", "Events"],
  ["scenarios", "/operations/scenarios", "Create your own scenarios"],
  ["settings", "/administration/settings", "Settings"],
  ["logs", "/administration/logs", "Logs"],
];

const browser = await chromium.launch({
  args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});

async function open(viewport, name) {
  const context = await browser.newContext({ viewport });
  // On a machine with no access to the public basemap, an empty one lets the map draw its own layers.
  if (process.env.GRIDEYE_E2E_BASEMAP === "empty") {
    await context.route("https://tiles.openfreemap.org/**", (route) =>
      route.request().url().includes("/styles/")
        ? route.fulfill({
            json: {
              version: 8,
              glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
              sources: {},
              layers: [
                { id: "background", type: "background", paint: { "background-color": "#f2f3f5" } },
              ],
            },
          })
        : route.fulfill({ status: 204, body: "" }),
    );
  }
  const page = await context.newPage();
  page.on("pageerror", (error) => check(false, `${name}: page error: ${error.message}`));
  page.on("response", (response) => {
    const url = response.url();
    if (url.startsWith(BASE) && response.status() >= 500) {
      check(false, `${name}: HTTP ${response.status()} ${url.slice(BASE.length)}`);
    }
  });
  return page;
}

async function signIn(page, next = "") {
  await page.goto(`${BASE}${next || "/"}`);
  await page.waitForURL(/\/login/);
  await page.fill("input[type=email]", EMAIL);
  await page.fill("input[type=password]", PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForURL((url) => url.pathname !== "/login");
}

try {
  const desktop = await open({ width: 1440, height: 900 }, "desktop");

  await desktop.goto(`${BASE}/monitoring/events`);
  check(desktop.url().includes("/login?next="), "a page without a session goes to the login");
  check((await desktop.request.get(`${BASE}/api/events`)).status() === 401, "the API routes need a session");
  await desktop.getByRole("heading", { name: "Demo accounts" }).waitFor();
  await shot(desktop, "login");
  await desktop.fill("input[type=email]", EMAIL);
  await desktop.fill("input[type=password]", "wrong");
  await desktop.click("button[type=submit]");
  await desktop.getByText("not correct").waitFor();
  check(true, "a wrong password is refused");
  await signIn(desktop, "/monitoring/events");
  check(new URL(desktop.url()).pathname === "/monitoring/events", "the login opens the requested page");

  for (const [name, path, heading] of PAGES) {
    await desktop.goto(`${BASE}${path}`);
    if (heading) await desktop.getByRole("heading", { name: heading, level: 1 }).waitFor();
    else await desktop.locator("canvas").first().waitFor();
    await desktop.waitForTimeout(heading ? 1200 : 5000);
    await fits(desktop, name);
    await shot(desktop, name);
  }

  // One scenario: the request, the choice, the result, a change, the report and the map.
  await desktop.goto(`${BASE}/operations/scenarios`);
  await desktop.locator("textarea").fill("Nemo Link is out for three days");
  await desktop.keyboard.press("Enter");
  await desktop.getByText("Which scenario must the engine calculate?").waitFor({ timeout: 60_000 });
  await shot(desktop, "scenario-question");
  await desktop.locator("form button[type=submit]").click();
  await desktop.getByText("Created scenario 1").waitFor({ timeout: 90_000 });
  await desktop.locator("textarea").waitFor({ timeout: 30_000 });
  await shot(desktop, "scenario-result");
  await desktop.locator("textarea").fill("make it one week");
  await desktop.keyboard.press("Enter");
  await desktop.getByText("to version 2").waitFor({ timeout: 90_000 });
  check(true, "a scenario is drafted, calculated and changed");
  await desktop.waitForTimeout(1500);
  await desktop.reload();
  await desktop.getByText("to version 2").filter({ visible: true }).waitFor({ timeout: 30_000 });
  check(true, "the chat opens again after a reload");
  const report = desktop.getByRole("button", { name: "PDF report" }).first();
  await report.click();
  const link = desktop.locator('aside a[href$="/report/pdf"]').first();
  await link.waitFor({ timeout: 60_000 });
  const pdf = await desktop.request.get(`${BASE}${await link.getAttribute("href")}`);
  check((await pdf.body()).subarray(0, 4).toString() === "%PDF", "the PDF report opens");
  await shot(desktop, "scenario-changed");
  await desktop.locator("aside").getByRole("link", { name: "Run in map" }).first().click();
  await desktop.waitForURL(/live-grid-map/);
  await desktop.waitForTimeout(8000);
  await shot(desktop, "scenario-on-map");

  const phone = await open({ width: 390, height: 844 }, "phone");
  await signIn(phone);
  for (const [name, path, heading] of PAGES) {
    await phone.goto(`${BASE}${path}`);
    if (heading) await phone.getByRole("heading", { name: heading, level: 1 }).waitFor();
    await phone.waitForTimeout(heading ? 1000 : 4000);
    await fits(phone, `phone ${name}`);
    await shot(phone, `phone-${name}`);
  }

  await desktop.goto(`${BASE}/administration/settings`);
  await desktop.getByRole("button", { name: "Sign out" }).click();
  await desktop.waitForURL(/\/login/);
  await desktop.goto(`${BASE}/monitoring/events`);
  check(desktop.url().includes("/login"), "after the sign-out the pages are closed");
} catch (error) {
  check(false, error.message);
} finally {
  await browser.close();
}

if (failures.length > 0) {
  console.error(`\n${failures.length} failed`);
  process.exit(1);
}
console.log("\nAll steps passed");
