import { expect, test } from "@playwright/test";
import { expectAccessible, PASSWORD, setUpBusiness, watchForErrors } from "./helpers";

test("an owner registers, adds a branch and a till, and signs back in", async ({ page }) => {
  const problems = watchForErrors(page);
  const { email, organizationId } = await setUpBusiness(page, "Ntinda Pharmacy", "pharmacy");
  await expect(page.getByRole("heading", { name: "Ntinda Pharmacy" })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "Business and staff" }).click();
  await page.getByRole("tab", { name: "Branches and tills" }).click();
  await page.getByRole("button", { name: "Add branch" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Enter the branch name")).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Name").fill("Bukoto");
  await page.getByLabel("Short code").fill("bkt");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "BKT", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Add till" }).click();
  await page.getByLabel("Name").fill("Front counter");
  await page.getByLabel("Short code").fill("T01");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Front counter", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto(`/o/${organizationId}/settings?tab=branches`);
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("form").getByRole("alert")).toBeVisible();
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(new RegExp(`/o/${organizationId}/settings`));
  expect(problems).toEqual([]);
});

test("settings and staff screens work and are accessible", async ({ page }) => {
  const problems = watchForErrors(page);
  const { organizationId } = await setUpBusiness(page);
  await page.goto(`/o/${organizationId}/settings?tab=business`);
  await page.getByLabel("Tax number (TIN)").fill("1000123456");
  await page.getByLabel("Largest discount a cashier can give (%)").fill("7.5");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Largest discount a cashier can give (%)")).toHaveValue("7.5");
  await expectAccessible(page);

  await page.getByRole("tab", { name: "Staff" }).click();
  await page.getByRole("button", { name: "Invite someone" }).click();
  await page.getByLabel("Email").fill("cashier@example.com");
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByRole("cell", { name: "cashier@example.com", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Activity log" }).click();
  await expect(page.getByRole("cell", { name: "Organization updated" })).toBeVisible();
  await expectAccessible(page);
  expect(problems).toEqual([]);
});
