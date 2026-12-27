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

/** Fails on accessibility problems that automated checks can find. */
export async function expectAccessible(page: Page) {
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
