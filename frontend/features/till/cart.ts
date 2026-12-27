import { fixed, sum, toText, type Fixed } from "@/lib/money";
import { priceSale, type Priced } from "@/lib/pricing";
import type { OrgResult } from "@/lib/api";

export type TillItem = OrgResult<"get", "/till/items">["items"][number];

export interface CartLine {
  item: TillItem;
  quantity: string;
  discount: string;
}

export interface Cart {
  lines: CartLine[];
  /** Taken off the whole sale. */
  discount: string;
}

export const EMPTY_CART: Cart = { lines: [], discount: "0" };

export type CartAction =
  | { type: "add"; item: TillItem }
  | { type: "change"; packId: string; quantity?: string; discount?: string }
  | { type: "remove"; packId: string }
  | { type: "discount"; amount: string }
  | { type: "prices"; prices: { pack_id: string; price: string }[] }
  | { type: "clear" };

export function changeCart(cart: Cart, action: CartAction): Cart {
  const edit = (packId: string, change: (line: CartLine) => CartLine): Cart => ({
    ...cart,
    lines: cart.lines.map((line) => (line.item.id === packId ? change(line) : line)),
  });
  switch (action.type) {
    case "add":
      if (cart.lines.some((line) => line.item.id === action.item.id)) {
        return edit(action.item.id, (line) => ({
          ...line,
          quantity: toText(fixed(line.quantity) + fixed(1)),
        }));
      }
      return {
        ...cart,
        lines: [...cart.lines, { item: action.item, quantity: "1", discount: "0" }],
      };
    case "change":
      return edit(action.packId, (line) => ({
        ...line,
        quantity: action.quantity ?? line.quantity,
        discount: action.discount ?? line.discount,
      }));
    case "remove":
      return { ...cart, lines: cart.lines.filter((line) => line.item.id !== action.packId) };
    case "discount":
      return { ...cart, discount: action.amount };
    case "prices": {
      const prices = new Map(action.prices.map((row) => [row.pack_id, row.price]));
      return {
        ...cart,
        lines: cart.lines.map((line) => ({
          ...line,
          item: { ...line.item, price: prices.get(line.item.id) ?? line.item.price },
        })),
      };
    }
    case "clear":
      return EMPTY_CART;
  }
}

export interface CartTotals {
  lines: Priced[];
  discount: Fixed;
  tax: Fixed;
  total: Fixed;
}

export function priceCart(cart: Cart, taxInclusive: boolean, currency: string): CartTotals {
  const lines = priceSale(
    cart.lines.map((line) => ({
      quantity: line.quantity,
      unitPrice: line.item.price,
      discount: line.discount,
      taxRate: line.item.tax_rate,
    })),
    fixed(cart.discount),
    { taxInclusive, currency },
  );
  return {
    lines,
    discount: sum(lines.map((line) => line.discount)),
    tax: sum(lines.map((line) => line.tax)),
    total: sum(lines.map((line) => line.net + line.tax)),
  };
}

/** Names of items the till believes there is not enough of. The server decides. */
export function shortItems(cart: Cart): string[] {
  const needed = new Map<string, { units: Fixed; item: TillItem }>();
  for (const { item, quantity } of cart.lines) {
    if (item.is_service) continue;
    const units = (fixed(quantity) * fixed(item.units)) / fixed(1);
    const earlier = needed.get(item.variant_id)?.units ?? 0n;
    needed.set(item.variant_id, { units: earlier + units, item });
  }
  return [...needed.values()]
    .filter(({ units, item }) => units > fixed(item.sellable))
    .map(({ item }) => item.label);
}
