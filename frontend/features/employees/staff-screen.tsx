"use client";

import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { Activity } from "./activity";
import { Attendance } from "./attendance";
import { Employees } from "./employees";

export function StaffScreen() {
  return (
    <>
      <PageHeader title="Staff records" />
      <Tabs
        label="Staff records"
        items={[
          { id: "employees", label: "Employees", content: <Employees /> },
          { id: "activity", label: "Sales by person", content: <Activity /> },
          { id: "attendance", label: "Attendance", content: <Attendance /> },
        ]}
      />
    </>
  );
}
