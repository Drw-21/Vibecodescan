"use client";

import { useState } from "react";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Select } from "@/components/ui/field";
import { Card } from "@/components/ui/layout";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { formatDate } from "@/lib/dates";
import { formatNumber } from "@/lib/money";

export function Expiry() {
  const { branch } = useOrganization();
  const [days, setDays] = useState(90);
  const batches = useOrgGet("/stock/batches", {
    query: { branch_id: branch.id, expiring_within_days: days },
  });
  return (
    <Card>
      <div className="border-b border-line p-4">
        <Select
          aria-label="Period"
          className="w-auto"
          value={days}
          onChange={(event) => setDays(Number(event.target.value))}
        >
          <option value={0}>Expired or expiring today</option>
          <option value={30}>Next 30 days</option>
          <option value={90}>Next 90 days</option>
          <option value={180}>Next 180 days</option>
        </Select>
      </div>
      <DataTable
        label="Batches by expiry date"
        rows={batches.data}
        error={batches.error}
        retry={() => void batches.refetch()}
        rowKey={(row) => row.id ?? row.variant_id}
        empty="Nothing expires in this period"
        columns={[
          { header: "Item", cell: (row) => <span className="font-medium">{row.label}</span> },
          { header: "Batch", cell: (row) => row.number },
          { header: "Expires", cell: (row) => formatDate(row.expiry_date) },
          {
            header: "In stock",
            align: "right",
            cell: (row) => `${formatNumber(row.quantity)} ${row.unit}`,
          },
          {
            header: "Status",
            cell: (row) =>
              row.is_expired ? (
                <Badge tone="danger">Expired, not for sale</Badge>
              ) : (
                <Badge tone="warning">Sell first</Badge>
              ),
          },
        ]}
      />
    </Card>
  );
}
