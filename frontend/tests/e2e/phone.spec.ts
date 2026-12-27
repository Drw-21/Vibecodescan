import { expect, test } from "@playwright/test";
import { expectAccessible, setUpBusiness } from "./helpers";

test("the menu works on a phone and nothing scrolls sideways", async ({ page }) => {
  await setUpBusiness(page);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Business and staff" }).click();
  await page.getByRole("tab", { name: "Branches and tills" }).click();
  await expect(page.getByRole("cell", { name: "Main branch", exact: true }).first()).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  await expectAccessible(page);
});
