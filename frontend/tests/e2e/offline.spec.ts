import { expect, test, type Page } from "@playwright/test";
import {
  addProduct,
  api,
  expectAccessible,
  picture,
  setUpBusiness,
  watchForErrors,
} from "./helpers";

async function openTill(page: Page) {
  await page.getByRole("link", { name: "Till" }).click();
  await page.getByLabel("Cash in the drawer (UGX)").fill("0");
  await page.getByRole("button", { name: "Open till" }).click();
  await expect(page.getByRole("searchbox")).toBeFocused();
}

async function sellSoap(page: Page, cash = "10000") {
  await page.getByRole("button", { name: /^Soap/ }).click();
  await page.getByRole("button", { name: "Take payment" }).click();
  await page.getByRole("dialog").getByLabel("Cash received").fill(cash);
  await page.getByRole("button", { name: "Finish sale" }).click();
}

interface SaleRow {
  number: string;
  total: string;
}
const salesOf = async (page: Page, branchId?: string) =>
  (await api<{ items: SaleRow[] }>(page, "GET", `/sales?branch_id=${branchId}`)).items;

test("sell without a connection, restart, and send later", async ({ page, context }) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page);
  const soap = await addProduct(page, {
    name: "Soap",
    price: "2500",
    cost: "1800",
    stock: "2",
    barcode: "6001",
  });
  await openTill(page);
  await page.getByRole("button", { name: /^Connection/ }).click();
  await expect(page.getByText(/can sell at Main branch without a connection/)).toBeVisible();
  await page.keyboard.press("Escape");

  await context.setOffline(true);
  await page.getByRole("searchbox").fill("soa");
  await expect(page.getByText("No connection", { exact: true }).first()).toBeVisible();
  await sellSoap(page);
  await expect(page.getByText("Saved on this device")).toBeVisible();
  await expect(page.getByRole("dialog").getByText(/-OFF-/)).toBeVisible();
  await expectAccessible(page);
  await picture(page, "offline-receipt");
  await page.getByRole("button", { name: "Next sale" }).click();

  // The browser is closed and opened again, still without a connection.
  await page.reload();
  await expect(page.getByText("1 piece left")).toBeVisible();
  const search = page.getByRole("searchbox");
  await search.pressSequentially("6001");
  await search.press("Enter");
  await expect(page.getByLabel("Quantity of Soap")).toHaveValue("1");
  await page.getByRole("button", { name: "Take payment" }).click();
  await page.getByRole("dialog").getByLabel("Cash received").fill("2500");
  await page.getByRole("button", { name: "Finish sale" }).click();
  await page.getByRole("button", { name: "Next sale" }).click();
  await picture(page, "offline-till");
  // More than there is: the goods are in the customer's hands, so it is accepted.
  await sellSoap(page);
  await page.getByRole("button", { name: "Next sale" }).click();

  await page.getByRole("button", { name: "Close till" }).click();
  await expect(page.getByText(/3 sales are waiting to be sent/)).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /3 to send/ }).click();
  await expectAccessible(page);
  await picture(page, "offline-status");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByText(/3 sales are only on this device/)).toBeVisible();
  await page.getByRole("button", { name: "Stay" }).click();

  await context.setOffline(false);
  await expect(page.getByRole("button", { name: "Connection: everything is sent" })).toBeVisible({
    timeout: 25_000,
  });
  const sales = await salesOf(page, soap.branchId);
  expect(sales.map((sale) => Number(sale.total))).toEqual([2500, 2500, 2500]);

  await page.getByRole("link", { name: "Sales" }).click();
  await page.getByRole("tab", { name: "Offline sales to check" }).click();
  await expect(page.getByText(/1 piece of Soap more were sold/)).toBeVisible();
  await expectAccessible(page);
  await picture(page, "offline-issues");
  await page.getByRole("button", { name: /^Settle/ }).click();
  await page.getByLabel("What did you find?").fill("Found one more behind the counter");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Nothing to check")).toBeVisible();
  expect(
    problems.filter((text) => !/ERR_INTERNET_DISCONNECTED|Failed to fetch/.test(text)),
  ).toEqual([]);
});

test("a sale whose answer is lost is not made twice", async ({ page }) => {
  await setUpBusiness(page);
  const soap = await addProduct(page, { name: "Soap", price: "2500", cost: "1800", stock: "9" });
  await openTill(page);
  // The server saves the sale, but its answer never arrives.
  await page.route(/organizations\/[^/]+\/sales$/, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await sellSoap(page);
  await expect(page.getByText("Saved on this device")).toBeVisible();
  await page.getByRole("button", { name: "Next sale" }).click();
  await expect(page.getByRole("button", { name: "Connection: everything is sent" })).toBeVisible({
    timeout: 25_000,
  });
  expect(await salesOf(page, soap.branchId)).toHaveLength(1);
  await expect(page.getByText("8 piece left")).toBeVisible();
});
