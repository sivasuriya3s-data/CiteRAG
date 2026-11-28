import { chromium } from "playwright";

const BASE = "http://localhost:8501";
const PW = process.env.ADMIN_PW;
const out = (n) => `/work/screenshots/${n}.png`;
const errors = [];

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 860 }, colorScheme: "light" });
const page = await ctx.newPage();
page.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));

const step = async (name, fn) => { try { await fn(); console.log("PASS", name); } catch (e) { console.log("FAIL", name, "-", e.message.split("\n")[0]); } };

await step("signed-out shows login (not stuck on Loading)", async () => {
  await page.goto(BASE);
  await page.getByRole("heading", { name: "Document Q&A" }).waitFor({ timeout: 8000 });
  await page.getByLabel("Email").waitFor({ timeout: 2000 });
  await page.screenshot({ path: out("1-login") });
});

await step("wrong password shows an error", async () => {
  await page.getByLabel("Email").fill("admin@example.com");
  await page.getByLabel("Password").fill("definitely-wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("alert").waitFor({ timeout: 5000 });
});

await step("login works and shows the workspace", async () => {
  await page.getByLabel("Password").fill(PW);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "+ New chat" }).waitFor({ timeout: 8000 });
  await page.getByRole("heading", { name: "Knowledge base" }).waitFor();
  await page.waitForTimeout(800);
  await page.screenshot({ path: out("2-workspace-light") });
});

await step("session survives a reload", async () => {
  await page.reload();
  await page.getByRole("button", { name: "+ New chat" }).waitFor({ timeout: 8000 });
});

await step("document list shows the indexed PDF with a scope checkbox", async () => {
  await page.getByText("Ready").first().waitFor({ timeout: 5000 });
  const box = page.getByRole("checkbox").first();
  await box.check();
  await page.getByText("Searching 1 selected").waitFor();
  await page.getByText(/🔎 Searching/).waitFor();
  await page.screenshot({ path: out("3-scope") });
  await box.uncheck();
});

await step("refusal answer streams and renders (instant path)", async () => {
  await page.getByLabel("Your question").fill("What is the capital of France?");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByText("I don't know based on the provided documents.").first().waitFor({ timeout: 15000 });
  await page.getByRole("button", { name: "Copy answer" }).waitFor({ timeout: 5000 });
  await page.screenshot({ path: out("4-refusal") });
});

await step("conversation appears in sidebar and search filters it", async () => {
  await page.locator(".conv-title", { hasText: "capital of France" }).first().waitFor({ timeout: 5000 });
  await page.getByLabel("Search conversations").fill("zzzz");
  await page.getByText(/No matches/).waitFor();
  await page.getByLabel("Search conversations").fill("");
});

await step("export downloads markdown", async () => {
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 5000 }), page.getByRole("button", { name: "Export" }).click()]);
  if (!dl.suggestedFilename().endsWith(".md")) throw new Error("bad filename " + dl.suggestedFilename());
});

await step("theme toggle switches to dark", async () => {
  await page.getByRole("button", { name: /Theme:/ }).click();   // system -> light
  await page.getByRole("button", { name: /Theme:/ }).click();   // light -> dark
  const t = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  if (t !== "dark") throw new Error("data-theme=" + t);
  await page.waitForTimeout(300);
  await page.screenshot({ path: out("5-workspace-dark") });
});

await step("admin users modal lists users", async () => {
  await page.getByRole("button", { name: /Manage users/ }).click();
  await page.getByRole("dialog").getByText("admin@example.com").waitFor({ timeout: 5000 });
  await page.screenshot({ path: out("6-users") });
  await page.keyboard.press("Escape");
});

await step("mobile layout has no horizontal overflow", async () => {
  await page.setViewportSize({ width: 390, height: 780 });
  await page.waitForTimeout(300);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  if (overflow) throw new Error("page scrolls horizontally");
  await page.screenshot({ path: out("7-mobile") });
});

await step("sign out returns to login", async () => {
  await page.setViewportSize({ width: 1440, height: 860 });
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").waitFor({ timeout: 5000 });
});

console.log(errors.length ? "BROWSER ERRORS:\n" + errors.join("\n") : "No console/page errors");
await browser.close();
