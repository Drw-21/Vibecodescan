/**
 * The same price arithmetic as `backend/app/modules/sales/pricing.py`. Both are tested against
 * `shared/pricing-cases.json`.
 */
import { fixed, multiply, ratio, roundMoney, sum, type Fixed } from "./money";

export interface PriceLine {
  quantity: string;
  unitPrice: string;
  discount: string;
  taxRate: string;
}

export interface Priced {
  amount: Fixed;
  discount: Fixed;
  net: Fixed;
  tax: Fixed;
}

const ONE = fixed(1);

export function priceSale(
  lines: PriceLine[],
  saleDiscount: Fixed,
  options: { taxInclusive: boolean; currency: string },
): Priced[] {
  const round = (value: Fixed) => roundMoney(value, options.currency);
  const amounts = lines.map((line) => round(multiply(fixed(line.quantity), fixed(line.unitPrice))));
  const afterOwn = lines.map((line, index) => (amounts[index] ?? 0n) - fixed(line.discount));
  const whole = sum(afterOwn);
  let running = 0n;
  let sharedSoFar = 0n;
  return lines.map((line, index) => {
    const remaining = afterOwn[index] ?? 0n;
    running += remaining;
    // Multiply before dividing, so the share of a line is exact before it is rounded.
    const shared = whole === 0n ? 0n : round(share(saleDiscount, running, whole));
    const part = shared - sharedSoFar;
    sharedSoFar = shared;
    const taxable = remaining - part;
    const rate = fixed(line.taxRate);
    const net = options.taxInclusive ? round(ratio(taxable, ONE + rate)) : taxable;
    const tax = options.taxInclusive ? taxable - net : round(multiply(taxable, rate));
    return { amount: amounts[index] ?? 0n, discount: fixed(line.discount) + part, net, tax };
  });
}

function share(amount: Fixed, part: Fixed, whole: Fixed): Fixed {
  return (2n * amount * part + whole) / (2n * whole);
}
