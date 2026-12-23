import { expect, test } from "@playwright/test";

const TOKEN = process.env.IRONCLAD_E2E_TOKEN ?? "";

test.describe("IRONCLAD dashboard", () => {
  test.skip(!TOKEN, "IRONCLAD_E2E_TOKEN is not set");

  test("signs in and shows the honest empty state", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await page.getByLabel("Bootstrap token").fill(TOKEN);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Recovery posture" })).toBeVisible();
    await expect(page.getByText(/posture:/i).first()).toBeVisible();
    await expect(page.getByText("No repositories yet.").first()).toBeVisible();
  });

  test("navigation covers all twelve sections", async ({ page }) => {
    await page.goto("/");
    if (await page.getByRole("heading", { name: "Sign in" }).isVisible()) {
      await page.getByLabel("Bootstrap token").fill(TOKEN);
      await page.getByRole("button", { name: "Sign in" }).click();
    }
    const nav = page.getByRole("navigation", { name: "Main navigation" });
    for (const label of [
      "Overview",
      "Backup Jobs",
      "Repositories",
      "Snapshots",
      "Restore Center",
      "Verification",
      "Scheduling",
      "Retention",
      "Storage",
      "Recovery Intelligence",
      "Activity & Reports",
      "Settings",
    ]) {
      await expect(nav.getByRole("link", { name: label })).toBeVisible();
    }
    await nav.getByRole("link", { name: "Settings" }).click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
    await expect(page.getByText(/never stored in SQLite/i)).toBeVisible();
  });

  test("restore center requires a preview before execute", async ({ page }) => {
    await page.goto("/restore");
    if (await page.getByRole("heading", { name: "Sign in" }).isVisible()) {
      await page.getByLabel("Bootstrap token").fill(TOKEN);
      await page.getByRole("button", { name: "Sign in" }).click();
    }
    await expect(page.getByRole("heading", { name: "Restore Center" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Execute restore" })).toHaveCount(0);
    await expect(page.getByText("Preview first.")).toBeVisible();
  });
});
