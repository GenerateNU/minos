import {test, expect, type Page} from "@playwright/test";
import {google} from "./google";

test("home and sign-in responses cannot be stored", async ({ request }) => {
  for (const path of ["/", "/?signin=failed", "/api/auth/me", "/api/auth/google/callback"]) {
    const response = await request.get(path, { maxRedirects: 0 });
    expect(response.headers()["cache-control"], path).toContain("no-store");
  }
});

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const shot = (page: Page, name: string) =>
  page.screenshot({path: `e2e/screenshots/${name}.png`, fullPage: true});

async function createCycle(page: Page, name: string) {
  await page.getByLabel("Cycle name").fill(name);
  await button(page, "Create cycle").click();
  await expect(page.getByText(name, {exact:true})).toBeVisible();
}

async function start(page: Page, name: string) {
  await button(page, "Start interview").click();
  const cycles = page.getByLabel("Cycle", {exact:true});
  await expect(cycles.locator("option:checked")).toHaveText("Spring 2027");
  await expect(cycles.locator("option")).toHaveCount(2);
  await page.getByLabel("Candidate name").fill(name);
  await button(page, "Start interview").click();
  // The dev server compiles the console on its first visit, which can take
  // longer than the default 5 seconds in CI.
  await expect(page).toHaveURL(/\/s\/[0-9a-f-]+$/, { timeout: 30_000 });
}

test("Chief sets the active cycle and approves a Google account without a link", async ({page,browser})=>{
  await page.setViewportSize({width:1440,height:940});
  await page.goto("/");
  await expect(button(page,"Sign in with Google")).toBeVisible();
  await shot(page,"sign-in");
  await google(page,"chief@example.org");
  await expect(button(page,"Start interview")).toBeDisabled();
  await button(page,"Cycles").click();
  await createCycle(page,"Fall 2026");
  await createCycle(page,"Spring 2027");
  await button(page,"Set active").click();
  await expect(page.getByRole("row").filter({hasText:"Spring 2027"})).toContainText("Active");
  await shot(page,"cycles");
  await button(page,"Staff").click();
  const role = page.getByRole("combobox", { name: "Role" });
  const help = "Interviewers run and review their own interviews. Chiefs can also review all interviews and manage staff and cycles.";
  await expect(role.getByRole("option")).toHaveText(["Interviewer", "Chief"]);
  await expect(page.getByText(help, { exact: true })).toBeVisible();
  await expect(role).toHaveAccessibleDescription(help);
  await shot(page, "staff-roles");
  const email="alex@example.org";
  await page.getByLabel("Google email").fill("Alex@example.org");
  await button(page,"Add to allowlist").click();
  await expect(page.getByText(email,{exact:true})).toBeVisible();
  await expect(page.getByText(/^Expires /)).toBeVisible();
  await shot(page,"staff-pending");
  const guest=await browser.newPage({viewport:{width:1440,height:940}});
  await google(guest,email);
  await button(page,"Remove").click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Already enrolled — use Disable instead.");
  await expect(button(page,"Disable")).toBeVisible();
  await expect(button(page,"Remove")).toHaveCount(0);
  await expect(button(guest,"Staff")).toHaveCount(0);
  await expect(button(guest,"Cycles")).toHaveCount(0);
  await start(guest,"Morgan Lee");
  // Complete one interview through the real API to exercise the decision queue.
  const session = "/api" + new URL(guest.url()).pathname.replace("/s/", "/sessions/");
  const headers = { Origin: new URL(guest.url()).origin };
  const snapshot = await (await guest.request.get(session)).json();
  for (const criterion of snapshot.template.criteria) {
    const result = await guest.request.put(session + "/scores/" + criterion.id, {
      headers, data: {level:2,evidence:"Explained the tradeoff"},
    });
    expect(result.ok()).toBeTruthy();
  }
  await guest.request.put(session + "/strengths",{headers,data:{text:"Careful planning"}});
  expect((await guest.request.post(session + "/submit",{headers})).ok()).toBeTruthy();
  await guest.goto("/");
  await expect(guest.getByText("Morgan Lee")).toBeVisible();
  await start(guest,"Sam Rivera");
  await guest.goto("/");
  await button(page,"Sessions").click();
  await start(page,"Casey Chen");
  await page.goto("/");
  await expect(page.getByText("Sam Rivera")).toBeVisible();
  await expect(page.getByText("Casey Chen")).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"Morgan Lee"})).toContainText("Needs decision");
  await shot(page,"chief-home");
  await guest.reload();
  await expect(guest.getByText("Sam Rivera")).toBeVisible();
  await expect(guest.getByText("Casey Chen")).toHaveCount(0);
  await shot(guest,"interviewer-home");
  await button(page,"Cycles").click();
  await button(page,"Set active").click();
  await expect(page.getByRole("row").filter({hasText:"Fall 2026"})).toContainText("Active");
  await button(page,"Sessions").click();
  await expect(page.getByText("Fall 2026",{exact:true}).first()).toBeVisible();
  await expect(page.getByText("Sam Rivera")).toHaveCount(0);
  await button(guest,"Sign out").click();
  await expect(button(guest,"Sign in with Google")).toBeVisible();
  await button(page,"Staff").click();
  const fallback=button(page,"Sign-in link for "+email);
  await expect(fallback).toBeVisible();
  await shot(page,"staff");
  await fallback.click();
  await guest.goto(await page.getByLabel("Private link").inputValue());
  await button(guest,"Continue").click();
  await expect(guest.getByText(email,{exact:true}).first()).toBeVisible();
  await guest.close();
});
