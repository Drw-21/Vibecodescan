import { expect, test } from "@playwright/test";
import {
  addProduct,
  api,
  expectAccessible,
  picture,
  setUpBusiness,
  watchForErrors,
} from "./helpers";

test("sell, take split payment, refund and close the till", async ({ page }) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page);
  const dialog = page.getByRole("dialog");
  await addProduct(page, {
    name: "Soap",
    price: "2500",
    cost: "1800",
    stock: "10",
    barcode: "6001112223334",
  });
  await addProduct(page, { name: "Sugar 1kg", price: "4500", cost: "3900", stock: "20" });

  await page.getByRole("link", { name: "Till" }).click();
  await page.getByLabel("Cash in the drawer (UGX)").fill("50,000");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Open till" }).click();

  // A scanner types the code and presses Enter.
  const search = page.getByRole("searchbox", { name: "Scan a barcode or search" });
  await expect(search).toBeFocused();
  for (let scan = 0; scan < 2; scan++) {
    await search.pressSequentially("6001112223334");
    await search.press("Enter");
    await expect(search).toHaveValue("");
  }
  await page.getByRole("button", { name: /^Sugar 1kg/ }).click();
  await expect(page.getByLabel("Quantity of Soap")).toHaveValue("2");
  await expect(page.getByText("UGX 9,500")).toBeVisible();
  await page.getByRole("button", { name: "Discount" }).click();
  await dialog.getByLabel("Discount", { exact: true }).fill("500");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText("UGX 9,000")).toBeVisible();
  await expectAccessible(page);
  await picture(page, "till");

  await page.getByRole("button", { name: "Take payment" }).click();
  await page.getByRole("button", { name: "Split the payment" }).click();
  await dialog.getByLabel("Amount").fill("4000");
  await dialog.getByLabel("Transaction number").fill("MP240101.1234");
  await dialog.getByLabel("Cash received").fill("10000");
  await expect(page.getByText("Change: UGX 5,000")).toBeVisible();
  await expectAccessible(page);
  await picture(page, "payment");
  await page.getByRole("button", { name: "Finish sale" }).click();
  await expect(page.getByRole("dialog", { name: "Sale complete" })).toBeVisible();
  await expect(dialog.getByText("MTN Mobile Money")).toBeVisible();
  await picture(page, "receipt");
  await page.emulateMedia({ media: "print" });
  await expect(page.locator("[data-print]")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  await page.getByRole("button", { name: "Next sale" }).click();
  await expect(page.getByText("Nothing added yet")).toBeVisible();
  await expect(page.getByText("8 piece left")).toBeVisible();

  await page.getByRole("link", { name: "Sales" }).click();
  await page.getByRole("button", { name: /-000001/ }).click();
  await page.getByRole("button", { name: "Return items" }).click();
  await dialog.getByLabel("Soap").fill("1");
  await dialog.getByLabel("Put back on the shelf").check();
  await dialog.getByLabel("Reason").fill("Wrong size");
  await expectAccessible(page);
  await page.getByRole("button", { name: /Give back/ }).click();
  await expect(page.getByText("Return recorded")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("Partly returned")).toBeVisible();

  await page.getByRole("link", { name: "Till" }).click();
  await page.getByRole("button", { name: "Close till" }).click();
  // 50,000 at the start, 5,000 kept from the sale, less the refund of 2,369.
  await dialog.getByLabel("Cash counted (UGX)").fill("52000");
  await dialog.getByRole("button", { name: "Close till" }).click();
  await expect(page.getByText("The cash is UGX 631 short.")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("heading", { name: "Open the till" })).toBeVisible();
  expect(problems).toEqual([]);
});

test("sell on credit and take the payment later", async ({ page }) => {
  await setUpBusiness(page);
  const dialog = page.getByRole("dialog");
  await addProduct(page, { name: "Cement", price: "38000", cost: "34000", stock: "50" });
  await page.getByRole("link", { name: "Customers" }).click();
  await page.getByRole("button", { name: "Add customer" }).click();
  await dialog.getByLabel("Name").fill("Okello John");
  await dialog.getByLabel("Phone").fill("0772 000 001");
  await dialog.getByLabel("May owe up to (UGX)").fill("100000");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: "Okello John" })).toBeVisible();

  await page.getByRole("link", { name: "Till" }).click();
  await page.getByRole("button", { name: "Open till" }).click();
  await page.getByRole("button", { name: /^Cement/ }).click();
  await page.getByRole("button", { name: "Add customer" }).click();
  await page.getByRole("button", { name: /Okello John/ }).click();
  await page.getByRole("button", { name: "Take payment" }).click();
  await dialog.getByLabel("Paid with").selectOption("On credit");
  await page.getByRole("button", { name: "Finish sale" }).click();
  await page.getByRole("button", { name: "Next sale" }).click();

  await page.getByRole("link", { name: "Customers" }).click();
  await expect(page.getByRole("cell", { name: "UGX 38,000" })).toBeVisible();
  await page.getByRole("button", { name: "Okello John" }).click();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Take payment" }).click();
  await dialog.getByLabel("Amount (UGX)").fill("30000");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Payment recorded")).toBeVisible();
  const customers = await api<{ items: { balance: string }[] }>(page, "GET", "/customers");
  expect(Number(customers.items[0]?.balance)).toBe(8000);
});
