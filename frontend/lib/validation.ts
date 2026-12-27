import { z } from "zod";
import { fixed, isNumber } from "./money";

const clean = (text: string) => text.replace(/[,\s]/g, "");
const numeric = (message: string) =>
  z.string().transform(clean).refine(isNumber, { message, abort: true });

/** Money or a quantity typed by a person. Thousands separators are fine. */
export const amount = numeric("Enter a number").refine((value) => fixed(value) >= 0n, {
  message: "This cannot be negative",
});
export const positiveAmount = numeric("Enter a number").refine((value) => fixed(value) > 0n, {
  message: "This must be more than zero",
});
export const signedAmount = numeric("Enter a number");
export const percent = amount.refine((value) => fixed(value) <= fixed(100), {
  message: "This must be between 0 and 100",
});
/** An empty box means "not given". */
export const optionalAmount = z
  .string()
  .transform(clean)
  .refine((value) => value === "" || (isNumber(value) && fixed(value) >= 0n), {
    message: "Enter a number, or leave it empty",
  })
  .transform((value) => value || null);
export const optionalText = (max: number) =>
  z
    .string()
    .trim()
    .max(max, `Use at most ${max} characters`)
    .transform((value) => value || null);
export const optionalDate = z
  .string()
  .refine((value) => value === "" || /^\d{4}-\d{2}-\d{2}$/.test(value), "Enter a date")
  .transform((value) => value || null);
export const requiredText = (message: string, max = 200) =>
  z.string().trim().min(1, message).max(max, `Use at most ${max} characters`);
