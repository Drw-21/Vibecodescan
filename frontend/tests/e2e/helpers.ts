import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const PASSWORD = "Correct-horse-9-battery";
export const uniqueEmail = (name: string) =>
  `${name}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

/** Registers an owner and sets up a business through the real screens. */
export async function setUpBusiness(page: Page, name = "Kira Shop", type = "general_retail") {
  const email = uniqueEmail("owner");
  await page.goto("/register");
  await page.getByLabel("Your name").fill("Amina Okello");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Business name").fill(name);
  await page.getByLabel("Type of business").selectOption(type);
  await page.getByRole("button", { name: "Create business" }).click();
  await expect(page).toHaveURL(/\/o\/.+\/dashboard/);
  const organizationId = new URL(page.url()).pathname.split("/")[2] ?? "";
  return { email, organizationId };
}

/** Prepares data through the API as the signed-in person, to keep tests short. */
export async function api<T>(page: Page, method: string, path: string, body?: unknown): Promise<T> {
  const organizationId = new URL(page.url()).pathname.split("/")[2] ?? "";
  return page.evaluate(
    async ({ method, path, body, organizationId }) => {
      const me = (await (await fetch("/api/v1/auth/me")).json()) as { csrf_token: string };
      const response = await fetch(`/api/v1/organizations/${organizationId}${path}`, {
        method,
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": me.csrf_token,
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const text = await response.text();
      if (!response.ok) throw new Error(`${method} ${path}: ${text}`);
      return (text ? JSON.parse(text) : null) as T;
    },
    { method, path, body, organizationId },
  );
}

interface Created {
  id: string;
  variants: { id: string; packs: { id: string }[] }[];
}

/** A product with stock, and optionally a barcode. */
export async function addProduct(
  page: Page,
  product: { name: string; price: string; cost: string; stock: string; barcode?: string },
) {
  const pack = { name: "piece", price: product.price, barcode: product.barcode ?? null };
  const created = await api<Created>(page, "POST", "/products", {
    name: product.name,
    variants: [{ packs: [pack] }],
  });
  const [branch] = await api<{ id: string }[]>(page, "GET", "/branches");
  const variantId = created.variants[0]?.id;
  await api(page, "POST", "/stock/adjustments", {
    branch_id: branch?.id,
    kind: "opening",
    lines: [{ variant_id: variantId, quantity: product.stock, unit_cost: product.cost }],
  });
  return { ...created, variantId, branchId: branch?.id };
}

/** Fails on accessibility problems that automated checks can find. */
export async function expectAccessible(page: Page) {
  // The title is set just after a page changes.
  await expect(page).toHaveTitle(/./);
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(
    results.violations.map(({ id, nodes }) => ({ id, where: nodes.map((node) => node.target) })),
  ).toEqual([]);
}

/** Collects script errors, including anything the content policy blocks. */
export function watchForErrors(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !/status of (4\d\d)/.test(message.text())) {
      problems.push(message.text());
    }
  });
  return problems;
}

/** Saves a picture when SCREENSHOTS names a folder, for people to look at. */
export async function picture(page: Page, name: string) {
  const folder = process.env.SCREENSHOTS;
  if (folder) await page.screenshot({ path: `${folder}/${name}.png` });
}
