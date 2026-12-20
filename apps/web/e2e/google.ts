import { expect, type Page } from "@playwright/test";
export async function google(page: Page, email: string, link = "/") {
  await page.route("https://accounts.google.com/**", async route => {
    const query = new URL(route.request().url()).searchParams;
    const callback = new URL(query.get("redirect_uri")!);
    callback.searchParams.set("code", email);
    callback.searchParams.set("state", query.get("state")!);
    await route.fulfill({status: 302, headers: {location: callback.href}});
  });
  await page.goto(link);
  await page.getByRole("button",{name:/with Google/}).click();
  await expect(page.getByText(email, {exact:true}).first()).toBeVisible();
}
