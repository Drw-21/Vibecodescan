"use client";

import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { formatDate } from "@/lib/dates";
import { formatMoney, formatNumber, formatPercent } from "@/lib/money";
import { Loaded, Stat } from "./query-state";

const GROUPS: Record<string, [string, string]> = {
  regular: ["Regular", "Come back about as often as they always have"],
  new: ["New", "First bought in the last 30 days"],
  one_time: ["Bought once", "More than 30 days ago, and not since"],
  slipping: ["Slipping away", "Quiet for over twice their usual time"],
  lost: ["Lost", "Nothing for over 180 days"],
};
const month = new Intl.DateTimeFormat("en-UG", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

export function Customers({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const report = useOrgGet("/insights/customers", { query: { branch_id: branchId } });
  return (
    <Loaded query={report}>
      {(data) => (
        <div className="space-y-5">
          <Notice>
            Counts only sales with a customer recorded. Groups under {data.smallest_group} people
            are left out to protect privacy, and restricted medicines never appear.
          </Notice>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Known customers" value={formatNumber(String(data.known_customers))} />
            <Stat label="Sales with a known customer" value={formatPercent(data.known_share, 0)}>
              Last 90 days
            </Stat>
            <Stat label="Bought more than once" value={formatPercent(data.repeat_share, 0)} />
            <Stat
              label="Usual time between visits"
              value={
                data.days_between_purchases === null
                  ? "–"
                  : `${formatNumber(data.days_between_purchases)} days`
              }
            />
          </div>
          <Card>
            <CardHeader title="Customer groups" />
            <DataTable
              label="Customer groups"
              rows={data.segments}
              rowKey={(row) => row.name}
              empty="Not enough customers yet"
              columns={[
                {
                  header: "Group",
                  cell: (row) => (
                    <>
                      <p className="font-medium">{GROUPS[row.name]?.[0] ?? row.name}</p>
                      <p className="text-muted">{GROUPS[row.name]?.[1]}</p>
                    </>
                  ),
                },
                { header: "Customers", align: "right", cell: (row) => row.customers },
                {
                  header: "Sales so far",
                  align: "right",
                  secondary: true,
                  cell: (row) => formatMoney(row.sales, settings.currency),
                },
                {
                  header: "Yearly profit each (estimate)",
                  align: "right",
                  cell: (row) => formatMoney(row.yearly_profit, settings.currency),
                },
              ]}
            />
          </Card>
          <Card>
            <CardHeader title="Do new customers come back?" />
            <DataTable
              label="Do new customers come back?"
              rows={data.cohorts}
              rowKey={(row) => row.month}
              empty="Not enough customers yet"
              columns={[
                {
                  header: "First bought in",
                  cell: (row) => month.format(new Date(`${row.month}T00:00:00Z`)),
                },
                { header: "Customers", align: "right", cell: (row) => row.customers },
                {
                  header: "Bought again in each later month",
                  cell: (row) =>
                    row.returned.map((share) => formatPercent(share, 0)).join(", ") || "Too early",
                },
              ]}
            />
          </Card>
          {data.slipping.length > 0 && (
            <Card>
              <CardHeader title="Customers slipping away" />
              <DataTable
                label="Customers slipping away"
                rows={data.slipping}
                rowKey={(row) => row.customer_id}
                empty="None"
                columns={[
                  { header: "Customer", cell: (row) => row.name },
                  { header: "Last bought", cell: (row) => formatDate(row.last_bought_on) },
                  {
                    header: "Usually every",
                    align: "right",
                    cell: (row) => `${formatNumber(row.usual_days_between)} days`,
                  },
                ]}
              />
            </Card>
          )}
          <Card>
            <CardHeader title="Bought together" />
            <DataTable
              label="Bought together"
              rows={data.pairs}
              rowKey={(row) => `${row.first}+${row.second}`}
              empty="No clear pairs in the last 90 days"
              columns={[
                { header: "Items", cell: (row) => `${row.first} and ${row.second}` },
                { header: "Sales", align: "right", cell: (row) => row.sales },
                {
                  header: "Against chance",
                  align: "right",
                  cell: (row) => `${formatNumber(row.lift)} times`,
                },
              ]}
            />
          </Card>
        </div>
      )}
    </Loaded>
  );
}
