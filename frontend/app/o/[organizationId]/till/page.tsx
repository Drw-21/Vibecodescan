import type { Metadata } from "next";
import { TillScreen } from "@/features/till/till-screen";

export const metadata: Metadata = { title: "Till" };

export default function Page() {
  return <TillScreen />;
}
