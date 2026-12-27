import type { Metadata } from "next";
import { PharmacyScreen } from "@/features/pharmacy/pharmacy-screen";

export const metadata: Metadata = { title: "Pharmacy" };

export default function Page() {
  return <PharmacyScreen />;
}
