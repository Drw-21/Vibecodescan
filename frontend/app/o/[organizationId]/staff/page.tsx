import type { Metadata } from "next";
import { StaffScreen } from "@/features/employees/staff-screen";

export const metadata: Metadata = { title: "Staff records" };

export default function Page() {
  return <StaffScreen />;
}
