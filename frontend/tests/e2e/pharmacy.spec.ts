import { expect, test } from "@playwright/test";
import { api, expectAccessible, picture, setUpBusiness, watchForErrors } from "./helpers";

test("prescription medicine is sold only with a prescription and a pharmacist", async ({
  page,
}) => {
  const problems = watchForErrors(page);
  await setUpBusiness(page, "Kira Pharmacy", "pharmacy");
  const [branch] = await api<{ id: string }[]>(page, "GET", "/branches");
  const product = await api<{ id: string; variants: { id: string }[] }>(page, "POST", "/products", {
    name: "Brandex",
    track_batches: true,
    variants: [{ name: "500mg", unit: "tablet", packs: [{ name: "tablet", price: "500" }] }],
  });
  await api(page, "POST", "/stock/adjustments", {
    branch_id: branch?.id,
    kind: "opening",
    lines: [
      {
        variant_id: product.variants[0]?.id,
        quantity: "100",
        unit_cost: "200",
        batch_number: "LOT-7",
        expiry_date: "2031-01-31",
      },
    ],
  });
  const dialog = page.getByRole("dialog");
  const save = dialog.getByRole("button", { name: "Save" });

  await page.getByRole("link", { name: "Pharmacy" }).click();
  await expect(page.getByText("No details", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Edit Brandex" }).click();
  await dialog.getByLabel("Generic name").fill("Testamol");
  await dialog.getByLabel("Selling rule").selectOption("Controlled medicine");
  await expectAccessible(page);
  await save.click();
  await expect(page.getByRole("cell", { name: "Controlled medicine" })).toBeVisible();
  await page.getByRole("tab", { name: "Selling rules" }).click();
  await expectAccessible(page);

  // The owner is not a pharmacist until given that role. Patient records stay hidden.
  await expect(page.getByRole("tab", { name: "Prescriptions" })).toHaveCount(0);
  const me = await api<{ membership_id: string }>(page, "GET", "/me");
  const roles = await api<{ id: string; name: string }[]>(page, "GET", "/roles");
  await api(page, "PATCH", `/members/${me.membership_id}`, {
    role_ids: roles.filter((r) => ["Owner", "Pharmacist"].includes(r.name)).map((r) => r.id),
  });
  await page.reload();
  await page.getByRole("tab", { name: "Prescriptions" }).click();
  await page.getByRole("button", { name: "Record prescription" }).click();
  await dialog.getByLabel("Patient's name").fill("Patient One");
  await dialog.getByLabel("Prescriber's name").fill("Dr Example");
  await dialog.getByRole("combobox").fill("testamol");
  await dialog.getByRole("option", { name: /Brandex/ }).click();
  await dialog.getByLabel("Quantity (tablet)").fill("20");
  await expectAccessible(page);
  await save.click();
  await expect(page.getByRole("button", { name: "RX-000001" })).toBeVisible();

  await page.getByRole("link", { name: "Till" }).click();
  await page
    .getByLabel(/Cash in the drawer|Opening cash|Cash/)
    .first()
    .fill("0");
  await page.getByRole("button", { name: "Open till" }).click();
  await page.getByRole("button", { name: /Brandex/ }).click();
  await page.getByLabel(/Quantity of Brandex/).fill("10");
  await page.getByRole("button", { name: "Take payment" }).click();
  await expect(dialog.getByRole("button", { name: "Finish sale" })).toBeDisabled();
  await dialog.getByLabel("Prescription number").fill("RX-000001");
  await expectAccessible(page);
  await picture(page, "prescription-sale");
  await dialog.getByRole("button", { name: "Finish sale" }).click();
  await expect(dialog.getByText("Brandex 500mg")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Pharmacy" }).click();
  await page.getByRole("tab", { name: "Register" }).click();
  await expect(page.getByRole("cell", { name: "10 tablet" })).toBeVisible();
  await expect(page.getByText(/batch LOT-7/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("tab", { name: "Recalls" }).click();
  await page.getByRole("button", { name: "Recall a batch" }).click();
  await dialog.getByRole("combobox").fill("lot-7");
  await dialog.getByRole("option", { name: /Brandex/ }).click();
  await dialog.getByLabel("Reason").fill("Failed a quality test");
  await dialog.getByRole("button", { name: "Stop selling" }).click();
  await expect(dialog.getByRole("cell", { name: "90 tablet" })).toBeVisible();
  await expectAccessible(page);
  await picture(page, "recall");
  expect(problems).toEqual([]);
});
