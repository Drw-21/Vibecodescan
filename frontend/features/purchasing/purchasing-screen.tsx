"use client";

import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { useOrganization } from "@/hooks/use-organization";
import { Deliveries } from "./deliveries";
import { Invoices } from "./invoices";
import { Orders } from "./orders";
import { Suppliers } from "./suppliers";

export function PurchasingScreen() {
  const { branch, can } = useOrganization();
  return (
    <>
      <PageHeader title="Purchasing" description={`For ${branch.name}`} />
      <Tabs
        label="Purchasing"
        items={[
          { id: "orders", label: "Orders", content: <Orders /> },
          { id: "deliveries", label: "Deliveries", content: <Deliveries /> },
          ...(can("purchasing.pay")
            ? [{ id: "invoices", label: "Invoices", content: <Invoices /> }]
            : []),
          { id: "suppliers", label: "Suppliers", content: <Suppliers /> },
        ]}
      />
    </>
  );
}
