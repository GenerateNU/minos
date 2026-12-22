// Terminate TLS locally like Render. Forward raw bytes, including WebSocket upgrades.
import { chromium, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { connect } from "node:net";
import { createServer } from "node:tls";
import { createInterface } from "node:readline";

const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const token = (await input.next()).value;
const origin = "https://127.0.0.1:3443";
const pem = execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes",
  "-subj", "/CN=localhost", "-days", "1", "-keyout", "-", "-out", "-"],
  { stdio: ["ignore", "pipe", "ignore"] });
const proxy = createServer({ key: pem, cert: pem }, (client) => {
  const app = connect(3101, "127.0.0.1");
  client.on("error", () => app.destroy()).on("close", () => app.destroy());
  app.on("error", () => client.destroy()).on("close", () => client.destroy());
  client.pipe(app).pipe(client);
});
proxy.listen(3443, "127.0.0.1");
const browser = await chromium.launch();
const options = { ignoreHTTPSErrors: true, baseURL: origin, viewport: { width: 1920, height: 1080 } };

async function interview(label) {
  const staff = await browser.newPage(options);
  await staff.context().addCookies([{ name: "minos", value: token, url: origin, secure: true }]);
  await staff.goto("/");
  await staff.getByRole("button", { name: "Cycles", exact: true }).click();
  await staff.getByLabel("Cycle name").fill(label);
  await staff.getByRole("button", { name: "Create cycle" }).click();
  await expect(staff.getByText(label, { exact: true })).toBeVisible();
  await staff.getByRole("button", { name: "Sessions", exact: true }).click();
  const start = staff.getByRole("button", { name: "Start interview" });
  await start.click();
  await expect(staff.getByLabel("Template")).toHaveValue("demo-seed-library@1");
  await staff.getByLabel("Candidate name").fill("Synthetic " + label);
  await staff.getByLabel("Cycle", { exact: true }).selectOption({ label });
  await start.click();
  await staff.getByRole("button", { name: "Create candidate link" }).click();
  const guest = await browser.newPage(options);
  await guest.goto(await staff.getByLabel("Private candidate link").inputValue());
  await expect(guest.getByRole("heading", { name: "Seed library orientation" })).toBeVisible();
  for (const [name, view] of [["staff", staff], ["candidate", guest]]) {
    const header = view.locator("header").filter({ hasText: "Minos" });
    const icon = header.locator('img[src="/icon.svg"]');
    await expect(icon).toBeVisible();
    await icon.evaluate(image => image.decode());
    if (label === "Alpha") await header.screenshot({ path: `e2e/screenshots/icon-${name}.png` });
  }
  await staff.getByRole("navigation").getByRole("button", { name: /Sketch a seed shelf/ }).click();
  const editor = guest.locator(".cm-content[contenteditable=true]");
  await editor.click();
  await guest.keyboard.press("Control+End");
  await guest.keyboard.insertText(label);
  const mirror = staff.locator(".cm-content").first();
  await expect(mirror).toContainText(label);
  await expect(guest.getByText("Demo facilitator note")).toHaveCount(0);
  const canvas = guest.locator("canvas.interactive");
  await canvas.click();
  await guest.keyboard.press("r");
  const box = await canvas.boundingBox();
  await guest.mouse.move(box.x + 440, box.y + 180);
  await guest.mouse.down();
  await guest.mouse.move(box.x + 660, box.y + 300, { steps: 5 });
  await guest.mouse.up();
  await expect(staff.getByText("1 shape", { exact: true })).toBeVisible();
  return { guest, editor, mirror, label };
}

try {
  const page = await browser.newPage(options);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Sign in with Google" })).toBeVisible();
  for (const rel of ["icon", "apple-touch-icon"]) {
    const link = page.locator(`link[rel="${rel}"]`);
    await expect(link).toHaveAttribute("href", /^\/icon\.svg(\?|$)/);
    const icon = await page.request.get(await link.getAttribute("href"), { maxRedirects: 0 });
    expect(icon.status()).toBe(200);
    expect(icon.headers()["content-type"]).toContain("image/svg+xml");
  }
  await page.screenshot({ path: "e2e/screenshots/icon-login.png" });
  for (const path of ["docs", "redoc", "openapi.json"]) {
    expect((await page.request.get("/api/" + path)).status()).toBe(404);
  }
  expect((await page.request.post("/api/auth/google", { headers: { Origin: "https://wrong.example" } })).status()).toBe(403);
  const response = await page.request.post("/api/auth/google", { headers: { Origin: origin } });
  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toContain("no-store");
  expect((await page.context().cookies()).some(c => c.name === "attempt" && c.secure && c.httpOnly)).toBe(true);
  await page.request.get("/api/auth/google/callback?code=callback-marker");
  const rooms = [await interview("Alpha"), await interview("Bravo")];
  console.log("live");
  await input.next();
  for (const { guest, editor, mirror, label } of rooms) {
    await expect(editor).toContainText(label, { timeout: 30000 });
    await expect(guest.getByText("1 shape", { exact: true })).toBeVisible();
    await expect(mirror).not.toContainText(label === "Alpha" ? "Bravo" : "Alpha");
    await editor.click();
    await guest.keyboard.press("Control+End");
    await guest.keyboard.insertText(" recovered");
    await expect(mirror).toContainText(label + " recovered");
    await guest.screenshot({ path: "e2e/screenshots/image-" + label + ".png" });
  }
} finally {
  await browser.close();
  proxy.close();
  process.stdin.destroy();
}
