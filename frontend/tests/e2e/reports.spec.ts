import { expect, test } from "@playwright/test";
import {
  addProduct,
  api,
  expectAccessible,
  picture,
  setUpBusiness,
  watchForErrors,
} from "./helpers";

test("figures on the overview and in the accounts agree", async ({ page }) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page);
  const product = await addProduct(page, {
    name: "Cooking oil 1L",
    price: "8000",
    cost: "6000",
    stock: "20",
  });
  const devices = await api<{ id: string }[]>(page, "GET", "/devices");
  const shift = await api<{ id: string }>(page, "POST", "/shifts", {
    device_id: devices[0]?.id,
    opening_float: "0",
  });
  const packId = product.variants[0]?.packs[0]?.id;
  await api(page, "POST", "/sales", {
    shift_id: shift.id,
    lines: [{ pack_id: packId, quantity: "5", unit_price: "8000" }],
    payments: [{ method: "cash", amount: "40000" }],
  });
  const dialog = page.getByRole("dialog");

  await page.getByRole("link", { name: "Expenses" }).click();
  await page.getByRole("button", { name: "Add expense" }).click();
  await dialog.getByLabel("What was it for?").fill("Boda delivery");
  await dialog.getByLabel("Category").selectOption("Transport");
  await dialog.getByLabel("Amount (UGX)").fill("3,000");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "UGX 3,000" })).toBeVisible();

  await page.getByRole("link", { name: "Overview" }).click();
  const main = page.getByRole("main");
  await expect(main.getByText("UGX 40,000").first()).toBeVisible();
  await expect(main.getByText("25.0% of sales")).toBeVisible();
  await expect(main.getByText("UGX 7,000", { exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: /Line chart/ })).toBeVisible();
  await page.getByLabel("Period").selectOption("Last 7 days");
  await expect(main.locator(".recharts-line-curve")).toHaveCount(2);
  await picture(page, "overview");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Show table" }).click();
  await expect(page.getByRole("table", { name: "Sales and gross profit" })).toBeVisible();

  await page.getByRole("link", { name: "Accounts" }).click();
  await expect(page.getByRole("row", { name: "Net profit UGX 7,000" })).toBeVisible();
  await picture(page, "profit-and-loss");
  await expectAccessible(page);
  for (const [tab, row] of [
    ["Balance sheet", "Total assets UGX 127,000"],
    ["Cash flow", "Money at the end UGX 37,000"],
    ["Tax", "Difference UGX 0"],
  ] as const) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByRole("row", { name: row })).toBeVisible();
    await expectAccessible(page);
  }

  await page.getByRole("tab", { name: "Journal" }).click();
  await page.getByRole("button", { name: "New entry" }).click();
  await dialog.getByLabel("What is it for?").fill("Owner added money");
  await dialog.getByLabel("Account").nth(0).selectOption({ label: "1010 Bank account" });
  await dialog.getByLabel("Debit").nth(0).fill("500000");
  await dialog.getByLabel("Account").nth(1).selectOption({ label: "3000 Owner's capital" });
  await dialog.getByLabel("Credit").nth(1).fill("400000");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByText("Debits and credits must be equal")).toBeVisible();
  await expectAccessible(page);
  await dialog.getByLabel("Credit").nth(1).fill("500000");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Owner added money")).toBeVisible();
  await page.getByRole("tab", { name: "List of accounts" }).click();
  await page.getByRole("button", { name: "Bank account", exact: true }).click();
  await expect(dialog.getByRole("cell", { name: "Owner added money" })).toBeVisible();
  await expectAccessible(page);
  expect(problems).toEqual([]);
});

test("staff records and working hours", async ({ page }) => {
  await setUpBusiness(page);
  await page.getByRole("link", { name: "Business and staff" }).click();
  await page.getByRole("tab", { name: "Business" }).click();
  await page.getByLabel("Record working hours").check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();
  const dialog = page.getByRole("dialog");
  await page.getByRole("link", { name: "Staff records" }).click();
  await page.getByRole("button", { name: "Add employee" }).click();
  await dialog.getByLabel("Full name").fill("Amina Okello");
  await dialog.getByLabel("Sign-in account").selectOption("Amina Okello");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Amina Okello", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Overview" }).click();
  await page.getByRole("button", { name: "Start work" }).click();
  await page.getByRole("button", { name: "End work" }).click();
  await expect(page.getByRole("button", { name: "Start work" })).toBeVisible();
  await page.getByRole("link", { name: "Staff records" }).click();
  await page.getByRole("tab", { name: "Attendance" }).click();
  await expect(page.getByRole("cell", { name: "0 h 0 min" })).toBeVisible();
  await expectAccessible(page);
});
