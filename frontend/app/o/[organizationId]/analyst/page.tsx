import type { Metadata } from "next";
import { AnalystScreen } from "@/features/analyst/analyst-screen";

export const metadata: Metadata = { title: "Ask the analyst" };

export default function Page() {
  return <AnalystScreen />;
}
