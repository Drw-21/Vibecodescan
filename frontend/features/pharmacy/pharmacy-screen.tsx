"use client";

import { Notice } from "@/components/ui/feedback";
import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { useOrganization } from "@/hooks/use-organization";
import { Medicines } from "./medicines";
import { Prescriptions } from "./prescriptions";
import { Recalls } from "./recalls";
import { Register } from "./register";
import { Rules } from "./rules";

export function PharmacyScreen() {
  const { can, settings, branch } = useOrganization();
  if (!settings.pharmacy_enabled) {
    return (
      <Notice title="Pharmacy features are off">
        The owner can turn them on under Business and staff.
      </Notice>
    );
  }
  const [view, manage] = [can("pharmacy.view"), can("pharmacy.manage")];
  return (
    <>
      <PageHeader title="Pharmacy" description={`For ${branch.name}`} />
      <Tabs
        label="Pharmacy"
        items={[
          { id: "medicines", label: "Medicines", content: <Medicines /> },
          ...(view
            ? [
                { id: "prescriptions", label: "Prescriptions", content: <Prescriptions /> },
                { id: "register", label: "Register", content: <Register /> },
              ]
            : []),
          ...(manage
            ? [
                { id: "recalls", label: "Recalls", content: <Recalls /> },
                { id: "rules", label: "Selling rules", content: <Rules /> },
              ]
            : []),
        ]}
      />
    </>
  );
}
