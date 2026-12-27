"use client";

import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { fixed, formatMoney, formatPercent } from "@/lib/money";
import { Loaded, Stat } from "./query-state";

type Report = OrgResult<"get", "/insights/changes">;

export function Changes({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const period = usePeriod("week");
  const report = useOrgGet(
    "/insights/changes",
    { query: { ...period.dates, branch_id: branchId } },
    { enabled: period.isValid, placeholderData: (previous) => previous },
  );
  const signed = (value: string) => {
    const text = formatMoney(value, settings.currency);
    return fixed(value) > 0n ? text.replace(" ", " +") : text;
  };
  const table = (title: string, rows: Report["branches"], empty: string) => (
    <Card>
      <CardHeader title={title} />
      <DataTable
        label={title}
        rows={rows}
        rowKey={(row) => row.name}
        empty={empty}
        columns={[
          { header: "Name", cell: (row) => row.name },
          {
            header: "Before",
            align: "right",
            secondary: true,
            cell: (row) => formatMoney(row.before, settings.currency),
          },
          {
            header: "Now",
            align: "right",
            secondary: true,
            cell: (row) => formatMoney(row.after, settings.currency),
          },
          {
            header: "Change",
            align: "right",
            cell: (row) => <span className="font-medium">{signed(row.change)}</span>,
          },
        ]}
      />
    </Card>
  );
  return (
    <div className="space-y-5">
      <PeriodPicker {...period.props} />
      <Loaded query={report}>
        {(data) => (
          <>
            <p className="text-sm text-muted">
              Compared with {formatDate(data.previous_since)} to {formatDate(data.previous_until)},
              the same number of days just before.
            </p>
            <div className="grid gap-3 sm:grid-cols-3">
              <Stat label="Change in sales" value={signed(data.change)}>
                {data.change_share === null
                  ? "There were no sales before"
                  : `${formatPercent(data.change_share)} against ${formatMoney(data.previous_sales, settings.currency)}`}
              </Stat>
              <Stat label="From the number of sales" value={signed(data.from_sale_count)}>
                {data.previous_sale_count} before, {data.sale_count} now
              </Stat>
              <Stat label="From the size of sales" value={signed(data.from_sale_size)} />
            </div>
            {data.out_of_stock.length > 0 && (
              <Notice tone="warning" title="Sold before, and now out of stock">
                {data.out_of_stock.join(", ")}
              </Notice>
            )}
            <div className="grid gap-5 lg:grid-cols-2">
              {table("Products that fell", data.products_down, "None fell")}
              {table("Products that rose", data.products_up, "None rose")}
              {table("Categories", data.categories, "No sales")}
              {data.branches.length > 1 && table("Branches", data.branches, "No sales")}
            </div>
          </>
        )}
      </Loaded>
    </div>
  );
}
