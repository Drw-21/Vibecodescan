import type { Metadata } from "next";
import { PurchasingScreen } from "@/features/purchasing/purchasing-screen";

export const metadata: Metadata = { title: "Purchasing" };

export default function Page() {
  return <PurchasingScreen />;
}
