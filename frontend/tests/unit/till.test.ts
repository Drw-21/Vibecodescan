import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { changeCart, EMPTY_CART, priceCart, shortItems, type TillItem } from "@/features/till/cart";
import { fixed, toText } from "@/lib/money";
import { priceSale } from "@/lib/pricing";

interface Case {
  name: string;
  currency: string;
  tax_inclusive: boolean;
  discount: string;
  lines: { quantity: string; unit_price: string; discount: string; tax_rate: string }[];
  expected: { discount: string; net: string; tax: string }[];
}
const cases = JSON.parse(readFileSync("../shared/pricing-cases.json", "utf8")) as Case[];

describe("prices agree with the server", () => {
  it.each(cases)("$name", (example) => {
    const lines = example.lines.map((line) => ({
      quantity: line.quantity,
      unitPrice: line.unit_price,
      discount: line.discount,
      taxRate: line.tax_rate,
    }));
    const priced = priceSale(lines, fixed(example.discount), {
      taxInclusive: example.tax_inclusive,
      currency: example.currency,
    });
    expect(
      priced.map(({ discount, net, tax }) => ({
        discount: toText(discount),
        net: toText(net),
        tax: toText(tax),
      })),
    ).toEqual(example.expected);
  });
});

const item = (id: string, price: string, extra: Partial<TillItem> = {}): TillItem => ({
  id,
  variant_id: `v-${id}`,
  product_id: "p",
  label: id,
  pack_name: "piece",
  units: "1.000",
  unit: "piece",
  price,
  barcode: null,
  sku: null,
  tax_rate: "0",
  is_service: false,
  sellable: "3.000",
  ...extra,
});

describe("cart", () => {
  it("adds the same item again as a larger quantity", () => {
    const soap = item("soap", "2500");
    let cart = changeCart(EMPTY_CART, { type: "add", item: soap });
    cart = changeCart(cart, { type: "add", item: soap });
    expect(cart.lines).toHaveLength(1);
    expect(priceCart(cart, true, "UGX").total).toBe(fixed(5000));
    cart = changeCart(cart, { type: "prices", prices: [{ pack_id: "soap", price: "3000" }] });
    expect(priceCart(cart, true, "UGX").total).toBe(fixed(6000));
  });
  it("counts all packs of one item when checking stock", () => {
    const single = item("single", "100", { variant_id: "v" });
    const box = item("box", "900", { variant_id: "v", units: "3" });
    let cart = changeCart(EMPTY_CART, { type: "add", item: box });
    expect(shortItems(cart)).toEqual([]);
    cart = changeCart(cart, { type: "add", item: single });
    expect(shortItems(cart)).toEqual(["single"]);
  });
});
