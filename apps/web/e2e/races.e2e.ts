import { expect, test, type Page } from "@playwright/test";
import { google } from "./google";

function post(page: Page, action: string, data: object) {
  return page.request.post("/api/auth/" + action, {
    headers: { Origin: new URL(page.url()).origin },
    data,
  });
}

test("only one redemption succeeds and concurrent demotions preserve a Chief", async ({ page, browser }) => {
  await google(page, "chief@example.org");
  const second = await browser.newPage();
  const email = "second@example.org";
  const invite = await post(page, "invite", { email, role: "Chief" });
  await google(second, email, (await invite.json()).url);
  const firstId = (await (await page.request.get("/api/auth/me")).json()).id;
  const secondId = (await (await second.request.get("/api/auth/me")).json()).id;
  const outcomes = await Promise.all([
    post(page, "demote", { id: secondId }),
    post(second, "demote", { id: firstId }),
  ]);
  expect(outcomes.filter(r => r.ok())).toHaveLength(1);
  const winner = outcomes[0].ok() ? page : second;
  const id = outcomes[0].ok() ? secondId : firstId;
  async function link() {
    return (await (await post(winner, "fallback", { id })).json()).url.split("#login=")[1];
  }
  const old = await link();
  const target = outcomes[0].ok() ? email : "chief@example.org";
  expect((await post(winner, "revoke", { email: target })).ok()).toBeTruthy();
  const guest = await browser.newPage();
  await guest.goto("/");
  expect((await post(guest, "redeem", {token:old})).status()).toBe(400);
  const token = await link();
  const results = await Promise.all([post(guest,"redeem",{token}),post(guest,"redeem",{token})]);
  expect(results.map(r=>r.status()).sort()).toEqual([200,400]);
  expect((await post(winner, "disable", { id })).ok()).toBeTruthy();
  expect((await guest.request.get("/api/auth/me")).status()).toBe(401);
  await guest.close();
  await second.close();
});