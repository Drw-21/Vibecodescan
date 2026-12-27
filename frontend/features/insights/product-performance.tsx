"use client";

import { useState } from "react";
import { DataTable } from "@/components/ui/data-table";
import { controlClass } from "@/components/ui/field";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { cn } from "@/lib/cn";
import { fixed, formatMoney, formatNumber, formatPercent } from "@/lib/money";
import { Loaded } from "./query-state";

const ORDERS = { sales: "Most sales", gross_profit: "Most profit", margin: "Highest margin" };
const SHOWN = 100;

export function ProductPerformance({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const period = usePeriod("month");
  const [order, setOrder] = useState<keyof typeof ORDERS>("sales");
  const report = useOrgGet(
    "/insights/products",
    { query: { ...period.dates, branch_id: branchId } },
    { enabled: period.isValid, placeholderData: (previous) => previous },
  );
  const money = (value: string) => formatMoney(value, settings.currency);
  return (
    <div className="space-y-5">
      <PeriodPicker {...period.props} />
      <Loaded query={report}>
        {(data) => {
          const rows = [...data.products].sort((a, b) => {
            const difference = fixed(b[order] ?? "-1") - fixed(a[order] ?? "-1");
            return difference > 0n ? 1 : difference < 0n ? -1 : 0;
          });
          return (
            <>
              <Card>
                <CardHeader title="Products">
                  <select
                    aria-label="Order of products"
                    className={cn(controlClass, "w-auto")}
                    value={order}
                    onChange={(event) => setOrder(event.target.value as keyof typeof ORDERS)}
                  >
                    {Object.entries(ORDERS).map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </CardHeader>
                <DataTable
                  label="Product performance"
                  rows={rows.slice(0, SHOWN)}
                  rowKey={(row) => row.variant_id}
                  empty="No sales in this period"
                  columns={[
                    { header: "Product", cell: (row) => row.label },
                    {
                      header: "Quantity",
                      align: "right",
                      secondary: true,
                      cell: (row) => `${formatNumber(row.quantity)} ${row.unit}`,
                    },
                    { header: "Sales", align: "right", cell: (row) => money(row.sales) },
                    {
                      header: "Share",
                      align: "right",
                      secondary: true,
                      cell: (row) => formatPercent(row.share_of_sales),
                    },
                    {
                      header: "Gross profit",
                      align: "right",
                      cell: (row) => money(row.gross_profit),
                    },
                    { header: "Margin", align: "right", cell: (row) => formatPercent(row.margin) },
                  ]}
                />
                {rows.length > SHOWN && (
                  <p className="border-t border-line px-5 py-3 text-sm text-muted">
                    The first {SHOWN} of {rows.length} products.
                  </p>
                )}
              </Card>
              <Card>
                <CardHeader title="Categories" />
                <DataTable
                  label="Categories"
                  rows={data.categories}
                  rowKey={(row) => row.name}
                  empty="No sales in this period"
                  columns={[
                    { header: "Category", cell: (row) => row.name },
                    { header: "Sales", align: "right", cell: (row) => money(row.sales) },
                    {
                      header: "Gross profit",
                      align: "right",
                      cell: (row) => money(row.gross_profit),
                    },
                    { header: "Margin", align: "right", cell: (row) => formatPercent(row.margin) },
                  ]}
                />
              </Card>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
