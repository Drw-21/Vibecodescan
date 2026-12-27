import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import {
  addProduct,
  api,
  expectAccessible,
  picture,
  setUpBusiness,
  watchForErrors,
} from "./helpers";

function support(...values: string[]) {
  const server = process.env.E2E_DATABASE_SERVER ?? "localhost:55432";
  execFileSync("uv", ["run", "-q", "python", "-m", "tests.e2e_support", ...values], {
    cwd: "../backend",
    env: {
      ...process.env,
      BUSINESSOS_ENVIRONMENT: "test",
      BUSINESSOS_LOG_LEVEL: "ERROR",
      BUSINESSOS_DATABASE_URL: `postgresql+psycopg://businessos_app:app@${server}/businessos_e2e`,
      BUSINESSOS_MIGRATION_DATABASE_URL: `postgresql+psycopg://postgres:postgres@${server}/businessos_e2e`,
    },
  });
}

/** Two products, each sold once today. */
async function sellToday(page: Page) {
  const [till] = await api<{ id: string }[]>(page, "GET", "/devices");
  const shift = await api<{ id: string }>(page, "POST", "/shifts", {
    device_id: till?.id,
    opening_float: "0",
  });
  for (const name of ["Soap", "Sugar"]) {
    const product = await addProduct(page, { name, price: "2500", cost: "1500", stock: "40" });
    await api(page, "POST", "/sales", {
      shift_id: shift.id,
      lines: [{ pack_id: product.variants[0]?.packs[0]?.id, quantity: "1", unit_price: "2500" }],
      payments: [{ method: "cash", amount: "2500" }],
    });
  }
}

test("insights say when there is not enough history", async ({ page }) => {
  await setUpBusiness(page);
  await page.getByRole("link", { name: "Insights" }).click();
  await page.getByRole("tab", { name: "Forecast" }).click();
  await expect(page.getByText("No forecast yet")).toBeVisible();
  await page.getByRole("tab", { name: "Trends" }).click();
  await expect(page.getByText("Too early for trends")).toBeVisible();
  await page.getByRole("tab", { name: "Customers" }).click();
  await expect(page.getByText("Not enough customers yet").first()).toBeVisible();
});

test("insights from months of sales", async ({ page }) => {
  test.setTimeout(90_000);
  const problems = watchForErrors(page);
  const { organizationId } = await setUpBusiness(page);
  await sellToday(page);
  support("history", organizationId);

  await page.getByRole("link", { name: "Insights" }).click();
  await page.getByLabel("Items shown").selectOption("Everything");
  await expect(page.getByRole("cell", { name: /Soap/ })).toBeVisible();
  await expectAccessible(page);
  await picture(page, "insights-order");

  for (const [tab, text] of [
    ["What changed", "From the number of sales"],
    ["Trends", "Busy times"],
    ["Forecast", "Expected sales"],
    ["Products", "Product"],
    ["Customers", "Known customers"],
  ] as const) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByRole("tabpanel").getByText(text, { exact: true }).first()).toBeVisible();
    if (tab === "Forecast") await expect(page.locator(".recharts-line").first()).toBeVisible();
    await expectAccessible(page);
    await picture(page, `insights-${tab.toLowerCase().replaceAll(" ", "-")}`);
  }

  await page.getByRole("tab", { name: "Unusual figures" }).click();
  await page.getByRole("button", { name: /Look at Unusually high sales/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Explanation").fill("Bulk order from a school");
  await expectAccessible(page);
  await picture(page, "insights-unusual");
  await dialog.getByRole("button", { name: "Save review" }).click();
  await expect(page.getByText("Review saved")).toBeVisible();
  await page.getByLabel("Reviewed or not").selectOption("Reviewed");
  await expect(page.getByText("Bulk order from a school")).toBeVisible();
  expect(problems).toEqual([]);
});

test("the analyst answers only after the owner agrees", async ({ page }) => {
  const problems = watchForErrors(page);
  const { organizationId } = await setUpBusiness(page);
  await sellToday(page);
  await page.getByRole("link", { name: "Ask the analyst" }).click();
  await expect(page.getByText("Switched off")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "Business and staff" }).click();
  await page.getByRole("tab", { name: "Business", exact: true }).click();
  await page.getByLabel("AI business analyst").check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();

  await page.getByRole("link", { name: "Ask the analyst" }).click();
  await page.getByLabel("Your question").fill("How are sales today?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("status", { name: "Looking at your figures" })).toBeVisible();
  const [asked] = await api<{ id: string }[]>(page, "GET", "/analyst/questions");
  support("answer", organizationId, asked?.id ?? "");
  await expect(page.getByText("You have sold UGX 5,000 today.")).toBeVisible();
  await page.getByText("Figures behind this answer").click();
  await expect(page.getByText("Sales overview")).toBeVisible();
  await expectAccessible(page);
  await picture(page, "analyst");
  expect(problems).toEqual([]);
});
