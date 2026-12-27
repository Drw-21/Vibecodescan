import { z } from "zod";

export const email = z.email("Enter a valid email address");
export const newPassword = z
  .string()
  .min(10, "Use at least 10 characters")
  .max(200, "Use at most 200 characters");
const required = (message: string) => z.string().trim().min(1, message).max(200);

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "Enter your password"),
  one_time_code: z
    .string()
    .regex(/^\d{6}$/, "Enter the 6 digits")
    .or(z.literal("")),
});
export const registerSchema = z.object({
  full_name: required("Enter your name"),
  email,
  password: newPassword,
});
export const forgotSchema = z.object({ email });
export const resetSchema = z.object({ password: newPassword });
export const acceptSchema = z.object({
  full_name: required("Enter your name"),
  password: newPassword,
});
export const organizationSchema = z.object({
  name: required("Enter the business name"),
  kind: z.enum(["pharmacy", "general_retail", "supermarket", "hardware", "other"]),
  currency: z.string().regex(/^[A-Z]{3}$/, "Use a 3-letter code, such as UGX"),
  branch_name: required("Enter the branch name"),
  branch_code: z.string().regex(/^[A-Z0-9]{2,8}$/, "Use 2 to 8 capital letters or numbers"),
});
