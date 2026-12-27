"use client";

import { DataTable } from "@/components/ui/data-table";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { formatMoney } from "@/lib/money";

export function Activity() {
  const { settings } = useOrganization();
  const period = usePeriod("month");
  const report = useOrgGet(
    "/reports/staff-activity",
    { query: period.dates },
    { enabled: period.isValid },
  );
  const money = (value: string) => formatMoney(value, settings.currency);
  return (
    <Card>
      <CardHeader title="Sales by person">
        <PeriodPicker {...period.props} />
      </CardHeader>
      <DataTable
        label="Sales by person"
        rows={report.data}
        error={report.error}
        retry={() => void report.refetch()}
        rowKey={(row) => row.user_id}
        empty="No sales in this period"
        columns={[
          { header: "Name", cell: (row) => row.full_name },
          { header: "Sales", align: "right", cell: (row) => row.sale_count },
          { header: "Amount", align: "right", cell: (row) => money(row.sales) },
          {
            header: "Discounts",
            align: "right",
            secondary: true,
            cell: (row) => money(row.discounts),
          },
          { header: "Refunds", align: "right", secondary: true, cell: (row) => money(row.returns) },
          {
            header: "Till over or short",
            align: "right",
            cell: (row) => money(row.till_difference),
          },
        ]}
      />
    </Card>
  );
}
