import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright-core";

const baseUrl = process.env.STORE_SCREENSHOT_URL ?? "https://task.manager-sl.ru";
const email = process.env.STORE_SCREENSHOT_EMAIL;
const password = process.env.STORE_SCREENSHOT_PASSWORD;
const chrome = process.env.CHROME_PATH ?? "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const output = path.resolve("assets/store/google-play");
const tunnelOrigin = process.env.STORE_SCREENSHOT_TUNNEL_ORIGIN;
const useNodeProxy = process.env.STORE_SCREENSHOT_NODE_PROXY === "1";

if (!email || !password) {
  throw new Error("Set STORE_SCREENSHOT_EMAIL and STORE_SCREENSHOT_PASSWORD");
}

await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: chrome,
  headless: true,
  args: ["--no-proxy-server", "--disable-quic"],
});
const context = await browser.newContext({
  viewport: { width: 360, height: 640 },
  deviceScaleFactor: 3,
  isMobile: true,
  hasTouch: true,
  locale: "ru-RU",
  colorScheme: "light",
  ignoreHTTPSErrors: true,
});
const page = await context.newPage();
if (tunnelOrigin) {
  await page.route("https://task.manager-sl.ru/**", async (route) => {
    const source = new URL(route.request().url());
    const target = new URL(source.pathname + source.search, tunnelOrigin);
    await route.continue({ url: target.toString() });
  });
}
if (useNodeProxy) {
  await page.route("https://task.manager-sl.ru/**", async (route) => {
    const request = route.request();
    const headers = { ...request.headers() };
    delete headers.host;
    const response = await fetch(request.url(), {
      method: request.method(),
      headers,
      body: request.method() === "GET" || request.method() === "HEAD" ? undefined : request.postDataBuffer(),
    });
    await route.fulfill({
      status: response.status,
      headers: Object.fromEntries(response.headers.entries()),
      body: Buffer.from(await response.arrayBuffer()),
    });
  });
}

async function shot(name) {
  await page.screenshot({ path: path.join(output, name), fullPage: false });
}

try {
  await page.goto(baseUrl, { waitUntil: "domcontentloaded", timeout: 30_000 });
  await page.waitForLoadState("networkidle");
  const inputs = page.locator("input");
  await inputs.nth(0).fill(email);
  await inputs.nth(1).fill(password);
  await page.getByText("Войти", { exact: true }).click();
  if (process.env.STORE_SCREENSHOT_DEBUG) {
    await page.waitForTimeout(2000);
    console.log((await page.locator("body").innerText()).slice(0, 2000));
  }
  await page.getByText("Мой день", { exact: true }).waitFor({ timeout: 20_000 });
  await page.waitForTimeout(1200);
  await shot("01-my-day.png");

  await page.getByText("Задачи", { exact: true }).last().click();
  await page.getByText("Проверить карточку приложения", { exact: true }).first().waitFor();
  await page.waitForTimeout(500);
  await shot("02-tasks.png");

  await page.getByText("Проверить карточку приложения", { exact: true }).first().click();
  const subtasksHeading = page.getByText("Подзадачи", { exact: true });
  await subtasksHeading.waitFor();
  await subtasksHeading.scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  await shot("03-task-and-subtasks.png");

  await page.getByText("Календарь", { exact: true }).last().click();
  const addEvent = page.getByText("Добавить мероприятие", { exact: true });
  await addEvent.waitFor();
  await addEvent.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(500);
  await shot("04-calendar.png");

  await page.getByText("Проекты", { exact: true }).last().click();
  await page.getByText("Запуск мобильного приложения", { exact: true }).waitFor();
  await page.waitForTimeout(500);
  await shot("05-projects.png");
} finally {
  await browser.close();
}

console.log(output);

const cleanupProjectId = process.env.STORE_SCREENSHOT_CLEANUP_PROJECT_ID;
if (cleanupProjectId) {
  const login = await fetch(`${baseUrl}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, timezone: "Europe/Moscow" }),
  });
  if (!login.ok) throw new Error(`Cleanup login failed: ${login.status}`);
  const { access_token: token } = await login.json();
  const removal = await fetch(`${baseUrl}/admin/projects/${cleanupProjectId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!removal.ok) throw new Error(`Cleanup failed: ${removal.status}`);
  console.log(`Removed screenshot project ${cleanupProjectId}`);
}
