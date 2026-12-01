// End-to-end browser run of the main GRIDEYE demo (docs/DEMO_SCRIPT.md, steps 1-14).
//
// Prerequisites: API on :8000 freshly seeded (`python -m app.seed.seed --reset`), web on :3000.
// Usage: node e2e/demo-flow.mjs [outDir]
// Writes one screenshot per step to outDir (default ./e2e/out) and exits non-zero on failure.
import fs from "node:fs";
import { createRequire } from "node:module";

// Resolved with require() so a globally installed Playwright also works (npm i -D playwright otherwise).
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.GRIDEYE_WEB_URL || "http://localhost:3000";
const PASSWORD = process.env.GRIDEYE_DEMO_PASSWORD || "grideye-demo";
const OUT = process.argv[2] || "e2e/out";
fs.mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const errors = [];
let step = 0;

async function session(user) {
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(`${user}: ${e.message}`));
  await page.goto(`${BASE}/login`);
  await page.fill("input[type=email]", `${user}@grideye.demo`);
  await page.fill("input[type=password]", PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForURL(`${BASE}/`);
  return page;
}

async function shot(page, name) {
  step += 1;
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/${String(step).padStart(2, "0")}-${name}.png` });
  console.log(`✓ ${step}. ${name}`);
}

async function expectText(page, text, timeout = 20000) {
  await page.getByText(text, { exact: false }).first().waitFor({ timeout });
}

try {
  // Presenter replays stage 2: a single unverified trade-press report (steps 1-3).
  const presenter = await session("demo.presenter");
  await presenter.goto(`${BASE}/settings`);
  await presenter.getByRole("tab", { name: "Demo replay" }).click();
  await presenter.getByRole("button", { name: "Replay stage 2" }).click();
  await expectText(presenter, "Stage 2 replayed");
  await shot(presenter, "stage2-replayed");

  // Step 4: the event is on the map.
  await presenter.goto(`${BASE}/map`);
  await presenter.waitForSelector("canvas.maplibregl-canvas");
  await shot(presenter, "event-on-map");

  // Steps 5-6: Pieter gets a personalised P0 alert, labelled unverified, with routing reason.
  const pieter = await session("pieter.claes");
  await expectText(pieter, "critical");
  await pieter.getByRole("button", { name: /Notifications/ }).click();
  await expectText(pieter, "UNVERIFIED");
  await shot(pieter, "pieter-unverified-alert");

  // Stage 3: official announcement + syndicated copy -> confirmed, duplicate consolidated.
  await presenter.goto(`${BASE}/settings`);
  await presenter.getByRole("tab", { name: "Demo replay" }).click();
  await presenter.getByRole("button", { name: "Replay stage 3" }).click();
  await expectText(presenter, "Stage 3 replayed");
  const state = await (await presenter.request.get(`${BASE}/api/gx/demo/state`)).json();
  await presenter.goto(`${BASE}/events/${state.key_event_id}`);
  await expectText(presenter, "syndicated copy");
  await shot(presenter, "event-confirmed-sources");

  // Step 7: Pieter opens the company profile.
  const cos = await (await pieter.request.get(`${BASE}/api/gx/companies?q=Voltaris`)).json();
  const vid = cos[0].id;
  await pieter.goto(`${BASE}/companies/${vid}`);
  await expectText(pieter, "Knowledge gaps");
  await shot(pieter, "company-profile-gaps");

  // Steps 8-11: AI combines external evidence with internal records, finds the gap, drafts a request.
  await pieter.goto(`${BASE}/research?q=${encodeURIComponent("What does the Helion acquisition of Voltaris mean for our projects?")}`);
  await expectText(pieter, "Draft knowledge request", 40000);
  await shot(pieter, "ai-analysis-with-gap");
  await pieter.getByRole("button", { name: "Send request" }).first().click();
  await expectText(pieter, "Sent.");
  await shot(pieter, "request-sent");

  // Step 12: Lukas answers and confirms.
  const lukas = await session("lukas.weber");
  await lukas.goto(`${BASE}/knowledge`);
  await lukas.getByLabel("Answer").first().fill("Yes. Clause 14.2 of the framework agreement lets us terminate or renegotiate on a change of control, with 60 days' notice after closing.");
  await lukas.getByRole("button", { name: "Submit answer" }).first().click();
  await expectText(lukas, "Confirm before this becomes organizational knowledge");
  await lukas.getByRole("button", { name: /Confirm & store/ }).first().click();
  await expectText(lukas, "Stored in the knowledge base");
  await shot(lukas, "lukas-answers-and-confirms");

  // Step 13: the company profile now contains the answer.
  await pieter.goto(`${BASE}/companies/${vid}`);
  await pieter.getByRole("tab", { name: /Internal knowledge/ }).click();
  await expectText(pieter, "Clause 14.2");
  await shot(pieter, "profile-updated");

  // Step 14: Marc (executive, follows Voltaris) gets an enriched briefing.
  const marc = await session("marc.vermeulen");
  await marc.getByRole("button", { name: /Notifications/ }).click();
  await expectText(marc, "New internal knowledge on Voltaris");
  await shot(marc, "marc-enriched-update");
  await marc.keyboard.press("Escape");
  await marc.goto(`${BASE}/`);
  await expectText(marc, "New internal knowledge");
  await shot(marc, "marc-daily-brief");

  // Secondary demo: same event, different departmental intelligence.
  for (const role of ["grid_engineering", "regulatory", "innovation"]) {
    await presenter.goto(`${BASE}/`);
    await presenter.getByLabel("Active role").selectOption(role);
    await presenter.waitForTimeout(800);
    await shot(presenter, `secondary-${role}`);
  }

  if (errors.length) throw new Error(`Page errors:\n${errors.join("\n")}`);
  console.log(`\nDemo flow passed. Screenshots in ${OUT}`);
} catch (e) {
  console.error("✗ Demo flow failed:", e.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
