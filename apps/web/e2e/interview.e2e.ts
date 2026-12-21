import { google } from "./google";
import { expect, test, type Page } from "@playwright/test";

// One interview on the fictional seed library template, through the flow an
// interviewer takes. Screenshots go to e2e/screenshots for the human to look at.

const shot = (page: Page, name: string) =>
  page.screenshot({ path: `e2e/screenshots/${name}.png`, fullPage: true });

async function startInterview(page: Page, candidate: string) {
  await google(page, "chief@example.org");
  await page.getByRole("button", { name: "Cycles", exact: true }).click();
  await page.getByLabel("Cycle name").fill(`E2E ${candidate}`);
  await page.getByRole("button", { name: "Create cycle" }).click();
  await expect(page.getByText(`E2E ${candidate}`, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Sessions", exact: true }).click();
  await page.getByRole("button", { name: "Start interview" }).click();
  // The form is ready once templates have loaded; typing earlier can be lost.
  await expect(page.getByLabel("Template")).toHaveValue("demo-seed-library@1", { timeout: 30_000 });
  await page.getByLabel("Candidate name").fill(candidate);
  await page.getByLabel("Cycle", { exact: true }).selectOption({ label: `E2E ${candidate}` });
  await page.getByLabel("Length").selectOption("75");
  await shot(page, "01-start");
  await page.getByRole("button", { name: "Start interview" }).click();
  await expect(page).toHaveURL(/\/s\/[0-9a-f-]+$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "Seed library orientation" })).toBeVisible();
}

async function scoreCriterion(page: Page, title: string, level: string, evidence: string) {
  await page.getByRole("button", { name: `${title}: ${level}` }).click();
  await expect(page.getByRole("button", { name: `${title}: ${level}` })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByLabel(`${title} evidence`).fill(evidence);
}

async function openPart(page: Page, title: string) {
  await page.getByRole("navigation").getByRole("button", { name: new RegExp(title) }).click();
}

const beforeSubmit = (page: Page) => page.getByTestId("before-submit");

test("scores and time survive a refresh", async ({ page }) => {
  await startInterview(page, "Refresh Candidate");
  await scoreCriterion(page, "Visitor needs", "Meets", "Asked who the visitors are");
  await page.getByLabel("Private notes").fill("Warm, asked good questions");
  // Evidence has saved once the API stops listing it as missing. Notes have no
  // such signal, so give their half-second save a moment.
  await expect(beforeSubmit(page)).not.toContainText("Visitor needs");
  await page.waitForTimeout(1500);

  await page.reload();

  await expect(page.getByRole("button", { name: "Visitor needs: Meets" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByLabel("Visitor needs evidence")).toHaveValue("Asked who the visitors are");
  await expect(page.getByLabel("Private notes")).toHaveValue("Warm, asked good questions");
  await expect(page.getByRole("navigation")).not.toContainText("0:00 · ~15 min");
  await shot(page, "02-after-refresh");
});

test("submit stays blocked until everything is in, then the scorecard adds up", async ({
  page,
}) => {
  await startInterview(page, "Full Candidate");
  const submit = page.getByRole("button", { name: "Submit scorecard" });
  await expect(submit).toBeDisabled();
  await expect(beforeSubmit(page)).toContainText("Seed library orientation:");
  await expect(beforeSubmit(page)).toContainText("Wrap up:");

  await scoreCriterion(page, "Visitor needs", "Strong", "Named three visitor groups");
  await scoreCriterion(page, "Packet labels", "Meets", "Read the labels aloud");

  await openPart(page, "Sort an incoming donation");
  await scoreCriterion(page, "Inventory count", "Meets", "Counted by type");
  await scoreCriterion(page, "Sorting plan", "Meets", "Sorted by season");
  await page.getByRole("button", { name: "Places unlabeled packets in a loan bin." }).click();
  await page.getByLabel("Note on Places unlabeled packets in a loan bin.").fill("Once, then fixed it");

  await openPart(page, "Sketch a seed shelf");
  await page.getByRole("button", { name: "Mark used" }).first().click();
  await scoreCriterion(page, "Shelf layout", "Strong", "Grouped by planting month");
  await scoreCriterion(page, "Unknown packets", "Not yet", "Guessed the species");
  await shot(page, "03-shelf");

  await openPart(page, "Wrap up");
  await expect(submit).toBeDisabled();
  await expect(beforeSubmit(page)).toContainText("Wrap up:");
  await scoreCriterion(page, "Demo summary", "Meets", "Clear two-minute summary");
  await page.getByLabel("What they do well").fill("Organised and calm under questions");
  await expect(beforeSubmit(page)).toHaveCount(0, { timeout: 5000 });
  await expect(submit).toBeEnabled();
  await shot(page, "04-ready-to-submit");

  let snapshots = 0;
  page.on("request", request => {
    if (request.url().endsWith("/work")) snapshots++;
  });
  const rooms: string[] = [];
  page.on("websocket", socket => {
    if (socket.url().includes("/live/")) rooms.push(socket.url());
  });
  await submit.click();

  // The dev server compiles a route on its first visit, which can take a while.
  await expect(page).toHaveURL(/\/scorecard$/, { timeout: 30_000 });
  // 3 + 2 + 2 + 2 + 3 + 1 + 2 = 15, out of 7 criteria times 3.
  await expect(page.getByTestId("total")).toContainText("15 / 21");
  await expect(page.getByTestId("total")).toContainText("7 of 7 scored");
  await expect(page.getByTestId("total")).toContainText("Needs discussion");
  await expect(page.getByText("Once, then fixed it")).toBeVisible();
  await expect(page.getByText("Hints used: 1")).toBeVisible();
  // Next keeps the console mounted but hidden after navigating, so match the
  // scorecard's paragraph, not the hidden textarea.
  await expect(page.locator("p", { hasText: "Organised and calm under questions" })).toBeVisible();
  await shot(page, "05-scorecard");
  await page.getByText("Saved work / Sketch a seed shelf").click();
  await expect(page.locator("details canvas.interactive")).toBeVisible({ timeout: 30000 });
  await expect(page.locator("details").getByText("Read only")).toHaveCount(2);
  await expect(page.locator("details .cm-content[contenteditable=true]")).toHaveCount(0);
  await page.getByText("Saved work / Sketch a seed shelf").click();
  await page.getByText("Saved work / Sketch a seed shelf").click();
  expect(rooms).toEqual([]);
  expect(snapshots).toBe(1);
  await shot(page, "saved-work");
});

test("candidate link follows the part, saves edits and revokes access", async ({ page, browser }) => {
  test.setTimeout(150_000);
  await startInterview(page, "Live Candidate");
  await page.getByRole("button", { name: "Create candidate link" }).click();
  const url = await page.getByLabel("Private candidate link").inputValue();
  const guest = await browser.newPage();
  const requests: string[] = [];
  guest.on("request", request => requests.push(request.url()));
  const token = url.split("#")[1];
  const bare = await browser.newPage();
  await bare.route("**/*", route => route.request().resourceType() === "script"
    ? route.abort() : route.continue());
  await bare.goto(url);
  expect(new URL(bare.url()).hash.length).toBe(0);
  await bare.close();
  await guest.goto(url);
  await expect(guest.getByRole("heading", { name: "Seed library orientation" })).toBeVisible();
  expect(guest.url()).toBe(url.split("#")[0]);
  await openPart(page, "Sketch a seed shelf");
  await expect(guest.getByText("Demo facilitator note")).toHaveCount(0);
  const editor = guest.locator(".cm-content[contenteditable=true]");
  await editor.click();
  await guest.keyboard.press("Control+End");
  await guest.keyboard.press("Enter");
  await guest.keyboard.type("Fresh packet D: mint");
  await expect(page.locator(".cm-content").first()).toContainText("Fresh packet");
  const canvas = guest.locator("canvas.interactive");
  await expect(canvas).toBeVisible({ timeout: 60000 });
  const loaded = await guest.evaluate(async () => {
    const faces = await document.fonts.load("20px Excalifont", "Shelf");
    return faces.length;
  });
  expect(loaded).toBeGreaterThan(0);
  expect(requests.some(r => new URL(r).pathname.startsWith("/excalidraw/fonts/"))).toBe(true);
  await guest.keyboard.press("Escape");
  await canvas.click();
  await guest.keyboard.press("r");
  const box = (await canvas.boundingBox())!;
  await guest.mouse.move(box.x + 440, box.y + 180);
  await guest.mouse.down();
  await guest.mouse.move(box.x + 660, box.y + 300, { steps: 5 });
  await guest.mouse.up();
  await expect(page.getByText("1 shape", { exact: true })).toBeVisible();
  await guest.reload();
  await expect(editor).toContainText("Fresh packet");
  await expect(guest.getByText("1 shape", { exact: true })).toBeVisible();
  await expect(guest.getByText("Demo facilitator note")).toHaveCount(0);
  await expect(guest.getByText("Live Candidate")).toHaveCount(0);
  await expect(canvas).toBeVisible();
  await shot(guest, "live-candidate");
  await page.locator("canvas.interactive").scrollIntoViewIfNeeded();
  await shot(page, "live-console");
  // Interrupt the browser connections while keeping both real servers running.
  await guest.context().setOffline(true);
  await expect(editor).toHaveCount(0);
  await page.getByRole("button", { name: "Reset to original" }).click();
  await guest.context().setOffline(false);
  await expect(editor).toBeVisible();
  await expect(guest.getByText("1 shape", { exact: true })).toBeVisible();
  await expect(editor).not.toContainText("Fresh packet");
  await openPart(page, "Sort an incoming donation");
  await expect(guest.getByRole("heading", { name: "Sort an incoming donation" })).toBeVisible();
  await expect(canvas).toHaveCount(0);
  await openPart(page, "Sketch a seed shelf");
  await expect(guest.getByText("1 shape", { exact: true })).toBeVisible();
  expect(requests.some(request => request.includes(token))).toBe(false);
  expect([...new Set(requests.filter(r => /^https?:/.test(r)).map(r => new URL(r).origin))])
    .toEqual([new URL(url).origin]);
  expect(await guest.evaluate(() => Reflect.get(window, "EXCALIDRAW_ASSET_PATH")))
    .toBe("/excalidraw/");
  const second = await browser.newPage();
  await second.goto(url);
  await expect(second.getByText("1 shape", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Revoke link", exact: true }).click();
  await expect(second.getByText(/ask.*new link/i)).toBeVisible();
  await second.close();
  await expect(guest.getByText(/ask.*new link/i)).toBeVisible();
  await shot(guest, "live-revoked");
  await guest.close();
});

test("another Chief can end a live interview link but cannot replace it", async ({ page, browser }) => {
  await startInterview(page, "Access Candidate");
  const origin = new URL(page.url()).origin;
  const sid = page.url().split("/").pop();
  const path = "/api/sessions/" + sid + "/candidate-link";
  const headers = { Origin: origin };
  const owner = page;
  const visitor = await browser.newPage();
  const chief = await browser.newPage();
  for (const [person, role] of [[visitor, "Interviewer"], [chief, "Chief"]] as const) {
    const email = "live-" + role.toLowerCase() + "@example.org";
    const approval = await owner.request.post("/api/auth/allowlist", { headers, data: { email, role } });
    expect(approval.ok()).toBeTruthy();
    await google(person, email);
  }
  expect((await visitor.request.post(path, { headers })).status()).toBe(404);
  expect((await visitor.request.delete(path, { headers })).status()).toBe(404);
  expect((await chief.request.post(path, { headers })).status()).toBe(403);
  await owner.getByRole("button", { name: "Create candidate link" }).click();
  const url = await owner.getByLabel("Private candidate link").inputValue();
  await visitor.goto(url);
  await expect(visitor.getByRole("heading", { name: "Seed library orientation" })).toBeVisible();
  await expect(visitor.getByText("live-interviewer@example.org")).toHaveCount(0);
  await chief.goto(owner.url());
  await expect(chief.getByRole("button", { name: "Create candidate link" })).toHaveCount(0);
  await chief.getByRole("button", { name: "Revoke link", exact: true }).click();
  await expect(visitor.getByText(/ask.*new link/i)).toBeVisible();
  // Leave the original Chief as the only Chief for the demotion race.
  const { id } = await (await chief.request.get("/api/auth/me")).json();
  expect((await owner.request.post("/api/auth/demote", { headers, data: { id } })).ok()).toBeTruthy();
  await visitor.close();
  await chief.close();
});
