import { expect, test } from "@playwright/test";
import { expectAccessible, picture, setUpBusiness, watchForErrors } from "./helpers";

test("add a medicine with packs, stock it by batch, then remove some", async ({ page }) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page, "Kira Pharmacy", "pharmacy");
  await page.getByRole("link", { name: "Products" }).click();
  await page.getByRole("button", { name: "Add product" }).click();
  await page.getByLabel("Product name").fill("Paracetamol");
  await page.getByLabel("Size, strength or colour").fill("500mg");
  await page.getByLabel("Price of 1 tablet (UGX)").fill("100");
  await page.getByRole("button", { name: "Add pack" }).click();
  await page.getByLabel("Pack name").fill("Strip");
  await page.getByLabel("Holds (tablet)").fill("10");
  await page.getByLabel("Pack price").fill("900");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("UGX 900")).toBeVisible();

  await page.getByRole("button", { name: "Paracetamol" }).click();
  await page.getByRole("form", { name: "Strip" }).getByLabel("Price (UGX)").fill("950");
  await page.getByRole("button", { name: "Save Strip" }).click();
  await expect(page.getByText("Strip saved")).toBeVisible();
  await expectAccessible(page);
  await page.keyboard.press("Escape");
  await expect(page.getByText("UGX 950")).toBeVisible();

  await page.getByRole("link", { name: "Stock" }).click();
  await page.getByRole("tab", { name: "Changes and counts" }).click();
  await page.getByRole("button", { name: "Add stock" }).click();
  await page.getByRole("combobox", { name: /Find an item/ }).fill("parac");
  await page.getByRole("option", { name: /Paracetamol/ }).click();
  await page.getByLabel("Quantity (tablet)").fill("200");
  await page.getByLabel("Cost of 1 (UGX)").fill("55");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Enter the batch number")).toBeVisible();
  await page.getByLabel("Batch number").fill("PX1");
  await page.getByLabel("Expiry date", { exact: true }).fill("2035-01-31");
  await expectAccessible(page);
  await picture(page, "add-stock");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Stock updated")).toBeVisible();

  await page.getByRole("button", { name: "Remove stock" }).click();
  await page.getByRole("combobox", { name: /Find an item/ }).fill("parac");
  await page.getByRole("option", { name: /Paracetamol/ }).click();
  await page.getByLabel("Batch").selectOption({ index: 1 });
  await page.getByLabel("Quantity (tablet)").fill("500");
  await page.getByLabel("Reason").fill("Water damage");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Only 200 tablet/)).toBeVisible();
  await page.getByLabel("Quantity (tablet)").fill("20");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();

  await page.getByRole("tab", { name: "What is in stock" }).click();
  await expect(page.getByRole("cell", { name: "180 tablet" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "UGX 9,900" })).toBeVisible();
  await picture(page, "stock");
  await expectAccessible(page);
  expect(problems).toEqual([]);
});

test("import products from a spreadsheet", async ({ page }) => {
  await setUpBusiness(page);
  await page.getByRole("link", { name: "Products" }).click();
  await page.getByRole("button", { name: "Import" }).click();
  const file = (text: string) => ({
    name: "products.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(text),
  });
  await page.getByLabel("CSV file").setInputFiles(file("name,price\nSoap,abc"));
  await expect(page.getByText("“abc” is not a number")).toBeVisible();
  await page
    .getByLabel("CSV file")
    .setInputFiles(file("name,price,opening_quantity,unit_cost\nSoap,2500,40,1800\nSalt,1000,,"));
  await page.getByRole("button", { name: "Import 2 products" }).click();
  await expect(page.getByText("2 products imported")).toBeVisible();
  await page.getByRole("link", { name: "Stock" }).click();
  await expect(page.getByRole("cell", { name: "40 piece" })).toBeVisible();
});
