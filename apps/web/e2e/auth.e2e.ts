import {test, expect} from "@playwright/test";
import {google} from "./google";

test("home and sign-in responses cannot be stored", async ({ request }) => {
  for (const path of ["/", "/?signin=failed", "/api/auth/me", "/api/auth/google/callback"]) {
    const response = await request.get(path, { maxRedirects: 0 });
    expect(response.headers()["cache-control"], path).toContain("no-store");
  }
});

test("Chief invites an Interviewer, who can return with a one-time link", async ({page,browser})=>{
  const chief = "chief@example.org";
  const email = "alex@example.org";
  await page.goto("/");
  await expect(page.getByRole("button",{name:/with Google/})).toBeVisible();
  await page.screenshot({path:"e2e/screenshots/sign-in.png"});
  await google(page,chief);
  await page.getByRole("button",{name:"Manage staff"}).click();
  await page.getByLabel("Invite email").fill(email);
  await page.getByRole("button",{name:"Create invite"}).click();
  const link=await page.getByLabel("Private link").inputValue();
  const guest=await browser.newPage();
  await google(guest,email,link);
  await expect(guest.getByText("Manage staff")).toHaveCount(0);
  await guest.screenshot({path:"e2e/screenshots/interviewer.png"});
  await guest.getByRole("button",{name:"Sign out"}).click();
  await expect(guest.getByRole("button",{name:/with Google/})).toBeVisible();
  await page.reload();
  await page.getByRole("button",{name:"Manage staff"}).click();
  await page.screenshot({path:"e2e/screenshots/staff.png"});
  await page.getByRole("button",{name:"Sign-in link for "+email}).click();
  const fallback=await page.getByLabel("Private link").inputValue();
  await guest.goto(fallback);
  await guest.getByRole("button",{name:"Continue",exact:true}).click();
  await expect(guest.getByText(email,{exact:true})).toBeVisible();
  await guest.close();
})
