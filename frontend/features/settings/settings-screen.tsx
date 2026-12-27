"use client";

import { PageHeader } from "@/components/ui/layout";
import { Tabs, type TabItem } from "@/components/ui/tabs";
import { useOrganization } from "@/hooks/use-organization";
import { AccountSettings } from "./account-settings";
import { AuditLog } from "./audit-log";
import { Branches } from "./branches";
import { BusinessSettings } from "./business-settings";
import { Staff } from "./staff";
import { Taxes } from "./taxes";

export function SettingsScreen() {
  const { can } = useOrganization();
  const tabs: TabItem[] = [
    { id: "me", label: "My account", content: <AccountSettings /> },
    { id: "business", label: "Business", content: <BusinessSettings /> },
    { id: "branches", label: "Branches and tills", content: <Branches /> },
  ];
  tabs.push({ id: "tax", label: "Tax", content: <Taxes /> });
  if (can("members.manage")) tabs.push({ id: "staff", label: "Staff", content: <Staff /> });
  if (can("audit.view")) tabs.push({ id: "audit", label: "Activity log", content: <AuditLog /> });
  return (
    <>
      <PageHeader title="Business and staff" />
      <Tabs label="Settings" items={tabs} />
    </>
  );
}
