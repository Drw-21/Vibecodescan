"use client";

import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { useOrganization } from "@/hooks/use-organization";
import { Adjustments } from "./adjustments";
import { Expiry } from "./expiry";
import { StockLevels } from "./stock-levels";
import { Transfers } from "./transfers";

export function StockScreen() {
  const { branch, branches } = useOrganization();
  return (
    <>
      <PageHeader title="Stock" description={`At ${branch.name}`} />
      <Tabs
        label="Stock"
        items={[
          { id: "levels", label: "What is in stock", content: <StockLevels key={branch.id} /> },
          { id: "expiry", label: "Expiry dates", content: <Expiry /> },
          { id: "changes", label: "Changes and counts", content: <Adjustments /> },
          ...(branches.length > 1
            ? [{ id: "transfers", label: "Moves between branches", content: <Transfers /> }]
            : []),
        ]}
      />
    </>
  );
}
