"use client";

import { useState } from "react";
import { controlClass } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { useOrganization } from "@/hooks/use-organization";
import { cn } from "@/lib/cn";
import { Anomalies } from "./anomalies";
import { Changes } from "./changes";
import { Customers } from "./customers";
import { Forecasts } from "./forecasts";
import { ProductPerformance } from "./product-performance";
import { StockAdvice } from "./stock-advice";
import { Trends } from "./trends";

export function InsightsScreen() {
  const { branches, branch, access } = useOrganization();
  const [branchId, setBranchId] = useState(access.all_branches ? "" : branch.id);
  const chosen = branchId || undefined;
  return (
    <>
      <PageHeader
        title="Insights"
        description="Worked out from your own records. Nothing is estimated without saying so."
        actions={
          branches.length > 1 && (
            <select
              aria-label="Branches shown"
              className={cn(controlClass, "w-auto")}
              value={branchId}
              onChange={(event) => setBranchId(event.target.value)}
            >
              <option value="">{access.all_branches ? "All branches" : "All my branches"}</option>
              {branches.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          )
        }
      />
      <Tabs
        label="Insights"
        items={[
          {
            id: "stock",
            label: "What to order",
            // Orders are placed for one branch, so this needs one.
            content: <StockAdvice branchId={chosen ?? branch.id} />,
          },
          { id: "changes", label: "What changed", content: <Changes branchId={chosen} /> },
          { id: "trends", label: "Trends", content: <Trends branchId={chosen} /> },
          { id: "forecast", label: "Forecast", content: <Forecasts branchId={chosen} /> },
          {
            id: "products",
            label: "Products",
            content: <ProductPerformance branchId={chosen} />,
          },
          { id: "customers", label: "Customers", content: <Customers branchId={chosen} /> },
          {
            id: "unusual",
            label: "Unusual figures",
            content: <Anomalies branchId={chosen} />,
          },
        ]}
      />
    </>
  );
}
