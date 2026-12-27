"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox } from "@/components/ui/field";
import { Card, PageHeader } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOrganization, useOrgList } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { fixed, formatMoney } from "@/lib/money";
import { CustomerDetails } from "./customer-details";
import { CustomerDialog } from "./customer-dialog";

export function CustomersScreen() {
  const { settings, can } = useOrganization();
  const { text, setText, search } = useSearch();
  const [owingOnly, setOwingOnly] = useState(false);
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const list = useOrgList("/customers", { query: { search, owing_only: owingOnly } });
  const points = fixed(settings.loyalty_spend_per_point) > 0n;
  return (
    <>
      <PageHeader
        title="Customers"
        actions={
          can("customers.manage") && <Button onClick={() => setAdding(true)}>Add customer</Button>
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-4 border-b border-line p-4">
          <SearchBox label="Search by name or phone" value={text} onText={setText} />
          <Checkbox
            label="Only those who owe"
            checked={owingOnly}
            onChange={(event) => setOwingOnly(event.target.checked)}
          />
        </div>
        <DataTable
          label="Customers"
          rowKey={(row) => row.id}
          empty={search || owingOnly ? "No customer found" : "No customers yet"}
          {...list}
          columns={[
            {
              header: "Name",
              cell: (row) => (
                <>
                  <Button variant="link" size="inline" onClick={() => setShown(row.id)}>
                    {row.name}
                  </Button>{" "}
                  {!row.is_active && <Badge>Inactive</Badge>}
                </>
              ),
            },
            { header: "Phone", cell: (row) => row.phone ?? "–" },
            {
              header: "Owes",
              align: "right",
              cell: (row) => (
                <span className={fixed(row.balance) > fixed(row.credit_limit) ? "text-danger" : ""}>
                  {formatMoney(row.balance, settings.currency)}
                </span>
              ),
            },
            {
              header: "May owe up to",
              align: "right",
              secondary: true,
              cell: (row) => formatMoney(row.credit_limit, settings.currency),
            },
            ...(points
              ? [
                  {
                    header: "Points",
                    align: "right" as const,
                    secondary: true,
                    cell: (row: { loyalty_points: number }) => row.loyalty_points,
                  },
                ]
              : []),
          ]}
        />
      </Card>
      {adding && <CustomerDialog onClose={() => setAdding(false)} />}
      {shown && <CustomerDetails customerId={shown} onClose={() => setShown(null)} />}
    </>
  );
}
