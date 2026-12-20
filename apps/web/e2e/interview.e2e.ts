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
});
