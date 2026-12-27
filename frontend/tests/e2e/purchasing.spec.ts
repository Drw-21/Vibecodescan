import { expect, test } from "@playwright/test";
import { addProduct, expectAccessible, picture, setUpBusiness, watchForErrors } from "./helpers";

test("order, receive, invoice and pay a supplier", async ({ page }) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page);
  await addProduct(page, { name: "Rice 25kg", price: "110000", cost: "90000", stock: "2" });
  const dialog = page.getByRole("dialog");
  const save = dialog.getByRole("button", { name: "Save" });

  await page.getByRole("link", { name: "Purchasing" }).click();
  await page.getByRole("tab", { name: "Suppliers" }).click();
  await page.getByRole("button", { name: "Add supplier" }).click();
  await dialog.getByLabel("Name").fill("Kampala Wholesale");
  await dialog.getByLabel("Days to pay an invoice").fill("30");
  await expectAccessible(page);
  await save.click();
  await expect(page.getByRole("button", { name: "Kampala Wholesale" })).toBeVisible();

  await page.getByRole("tab", { name: "Orders" }).click();
  await page.getByRole("button", { name: "New order" }).click();
  await dialog.getByLabel("Supplier").selectOption("Kampala Wholesale");
  await dialog.getByRole("combobox", { name: /Find an item/ }).fill("rice");
  await dialog.getByRole("option", { name: /Rice/ }).click();
  await dialog.getByLabel("Quantity").fill("10");
  await dialog.getByLabel("Cost each (UGX)").fill("92000");
  await expect(dialog.getByText("Total: UGX 920,000")).toBeVisible();
  await expectAccessible(page);
  await save.click();
  await page.getByRole("button", { name: "PO-000001" }).click();
  await dialog.getByRole("button", { name: "Mark as ordered" }).click();
  await dialog.getByRole("button", { name: "Receive goods" }).click();
  await dialog.getByLabel("Arrived").fill("6");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: "Add to stock" }).click();
  await expect(page.getByText("Partly arrived")).toBeVisible();

  await page.getByRole("tab", { name: "Deliveries" }).click();
  await page.getByRole("button", { name: "Record invoice" }).click();
  await dialog.getByLabel("Invoice number").fill("KW-771");
  await dialog.getByLabel("Amount (UGX)").fill("555000");
  await expect(dialog.getByText(/UGX 3,000 more/)).toBeVisible();
  await expectAccessible(page);
  await save.click();
  await page.getByRole("tab", { name: "Invoices" }).click();
  await page.getByRole("button", { name: "Pay", exact: true }).click();
  await dialog.getByLabel("Amount (UGX)").fill("500000");
  await save.click();
  await expect(page.getByRole("cell", { name: "UGX 55,000", exact: true })).toBeVisible();
  await picture(page, "invoices");
  await expectAccessible(page);

  await page.getByRole("link", { name: "Stock" }).click();
  await expect(page.getByRole("cell", { name: "8 piece" })).toBeVisible();
  expect(problems).toEqual([]);
});
