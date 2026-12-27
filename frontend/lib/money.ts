/**
 * Exact arithmetic for money and quantities. Values stay whole numbers of 1/10,000, so there are
 * no floating-point errors. The server always recalculates; this is for showing totals quickly.
 */
const SCALE = 10_000n;
const DECIMALS = 4;
const PATTERN = /^-?\d+(\.\d+)?$/;
const ZERO_DECIMAL_CURRENCIES = new Set(["UGX", "RWF", "BIF", "XAF", "XOF", "JPY", "KRW"]);

export type Fixed = bigint;

export function isNumber(text: string): boolean {
  return PATTERN.test(text.trim());
}

export function fixed(text: string | number): Fixed {
  const value = String(text).trim();
  if (!isNumber(value)) throw new Error(`Not a number: ${value}`);
  const negative = value.startsWith("-");
  const [whole = "0", fraction = ""] = value.replace("-", "").split(".");
  const digits = BigInt(whole + fraction.padEnd(DECIMALS, "0").slice(0, DECIMALS));
  return negative ? -digits : digits;
}

/** Division that rounds halves away from zero, as the server does. */
function divide(value: bigint, by: bigint): bigint {
  const sign = value < 0n !== by < 0n ? -1n : 1n;
  const a = value < 0n ? -value : value;
  const b = by < 0n ? -by : by;
  return (sign * (2n * a + b)) / (2n * b) || 0n;
}

export function multiply(a: Fixed, b: Fixed): Fixed {
  return divide(a * b, SCALE);
}

export function ratio(a: Fixed, b: Fixed): Fixed {
  return b === 0n ? 0n : divide(a * SCALE, b);
}

export function sum(values: Fixed[]): Fixed {
  return values.reduce((total, value) => total + value, 0n);
}

export function currencyDecimals(currency: string): number {
  return ZERO_DECIMAL_CURRENCIES.has(currency) ? 0 : 2;
}

export function roundMoney(value: Fixed, currency: string): Fixed {
  const step = 10n ** BigInt(DECIMALS - currencyDecimals(currency));
  return divide(value, step) * step;
}

/** Plain text for the API, such as "1500.5". */
export function toText(value: Fixed): string {
  const negative = value < 0n;
  const digits = (negative ? -value : value).toString().padStart(DECIMALS + 1, "0");
  const whole = digits.slice(0, -DECIMALS);
  const fraction = digits.slice(-DECIMALS).replace(/0+$/, "");
  return `${negative ? "-" : ""}${whole}${fraction ? `.${fraction}` : ""}`;
}

export function formatMoney(value: Fixed | string | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "–";
  const amount = typeof value === "bigint" ? value : fixed(value);
  return `${currency} ${formatNumber(roundMoney(amount, currency), currencyDecimals(currency))}`;
}

export function formatNumber(value: Fixed | string, minimumDecimals = 0): string {
  const text = toText(typeof value === "bigint" ? value : fixed(value));
  const [whole = "0", fraction = ""] = text.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const decimals = fraction.padEnd(minimumDecimals, "0");
  return decimals ? `${grouped}.${decimals}` : grouped;
}

export function formatPercent(rate: string | number | null | undefined, digits = 1): string {
  return rate === null || rate === undefined ? "–" : `${(Number(rate) * 100).toFixed(digits)}%`;
}
