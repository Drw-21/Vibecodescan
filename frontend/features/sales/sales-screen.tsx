"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Card, PageHeader } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { Tabs } from "@/components/ui/tabs";
import { useOrganization, useOrgList } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";
import { OfflineIssues } from "@/features/offline/offline-issues";
import { SaleDialog } from "./sale-dialog";
import { Shifts } from "./shifts";

export function SalesScreen() {
  const { branch, can } = useOrganization();
  return (
    <>
      <PageHeader
        title="Sales"
        description={can("sales.view") ? `At ${branch.name}` : `Your own sales at ${branch.name}`}
      />
      {can("shifts.manage") || can("sales.override") ? (
        <Tabs
          label="Sales"
          items={[
            { id: "sales", label: "Sales", content: <SalesList /> },
            ...(can("shifts.manage")
              ? [{ id: "shifts", label: "Till shifts", content: <Shifts /> }]
              : []),
            ...(can("sales.override")
              ? [{ id: "offline", label: "Offline sales to check", content: <OfflineIssues /> }]
              : []),
          ]}
        />
      ) : (
        <SalesList />
      )}
    </>
  );
}

function SalesList() {
  const { branch, settings } = useOrganization();
  const { text, setText, search } = useSearch();
  const [shown, setShown] = useState<string | null>(null);
  const list = useOrgList("/sales", { query: { branch_id: branch.id, number: search } });
  return (
    <Card>
      <div className="border-b border-line p-4">
        <SearchBox label="Search by receipt number" value={text} onText={setText} />
      </div>
      <DataTable
        label="Sales"
        rowKey={(row) => row.id}
        empty={search ? "No sale found" : "No sales yet"}
        {...list}
        columns={[
          {
            header: "Receipt",
            cell: (row) => (
              <Button variant="link" size="inline" onClick={() => setShown(row.id)}>
                {row.number}
              </Button>
            ),
          },
          { header: "When", cell: (row) => formatDateTime(row.occurred_at, settings.timezone) },
          { header: "Customer", secondary: true, cell: (row) => row.customer_name ?? "–" },
          {
            header: "Total",
            align: "right",
            cell: (row) => formatMoney(row.total, settings.currency),
          },
          {
            header: "Status",
            secondary: true,
            cell: (row) =>
              fixed(row.returned_total) === 0n ? (
                <Badge tone="good">Sold</Badge>
              ) : (
                <Badge tone="warning">
                  {row.returned_total === row.total ? "Returned" : "Partly returned"}
                </Badge>
              ),
          },
        ]}
      />
      {shown && <SaleDialog saleId={shown} onClose={() => setShown(null)} />}
    </Card>
  );
}
