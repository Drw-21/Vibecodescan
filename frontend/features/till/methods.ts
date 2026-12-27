export const METHOD_NAMES: Record<string, string> = {
  cash: "Cash",
  mtn_momo: "MTN Mobile Money",
  airtel_money: "Airtel Money",
  card: "Card",
  bank: "Bank transfer",
  credit: "On credit",
  loyalty: "Loyalty points",
};
export type Method = "cash" | "mtn_momo" | "airtel_money" | "card" | "bank" | "credit" | "loyalty";
export const MONEY_METHODS = ["cash", "mtn_momo", "airtel_money", "card", "bank"] as const;
/** Methods whose transaction number is worth writing down. */
export const HAS_REFERENCE = new Set(["mtn_momo", "airtel_money", "card", "bank"]);
