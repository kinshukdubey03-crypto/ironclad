import { chromium } from "playwright";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const base = process.env.IRONCLAD_E2E_URL ?? "http://127.0.0.1:8742";
const token =
  process.env.IRONCLAD_E2E_TOKEN ??
  readFileSync(process.env.IRONCLAD_TOKEN_FILE ?? "/tmp/ic-demo/config/api_token", "utf8").trim();
const outDir = resolve(process.cwd(), "..", "docs", "screenshots");
mkdirSync(outDir, { recursive: true });

const pages = [
  ["01-overview", "/"],
  ["02-jobs", "/jobs"],
  ["03-repositories", "/repositories"],
  ["04-snapshots", "/snapshots"],
  ["05-restore-center", "/restore"],
  ["06-verification", "/verification"],
  ["07-scheduling", "/scheduling"],
  ["08-retention", "/retention"],
  ["09-storage", "/storage"],
  ["10-intelligence", "/intelligence"],
  ["11-activity", "/activity"],
  ["12-settings", "/settings"],
];

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
const page = await context.newPage();
await page.goto(`${base}/`);
if (await page.getByRole("heading", { name: "Sign in" }).isVisible().catch(() => false)) {
  await page.getByLabel("Bootstrap token").fill(token);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Recovery posture" }).waitFor();
}
for (const [name, route] of pages) {
  await page.goto(`${base}${route}`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: true });
  console.log(`captured ${name}`);
}
await browser.close();
