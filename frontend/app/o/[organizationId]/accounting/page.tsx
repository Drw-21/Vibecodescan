import type { Metadata } from "next";
import { AccountingScreen } from "@/features/accounting/accounting-screen";

export const metadata: Metadata = { title: "Accounts" };

export default function Page() {
  return <AccountingScreen />;
}
