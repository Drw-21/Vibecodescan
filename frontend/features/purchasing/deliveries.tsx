"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox } from "@/components/ui/field";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgList } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { formatMoney, formatNumber } from "@/lib/money";
import { InvoiceDialog } from "./invoice-dialog";
import { ReceiveDialog } from "./receive-dialog";
import { ReturnDialog } from "./return-dialog";

export type Delivery = OrgResult<"get", "/goods-receipts">["items"][number];

export function Deliveries() {
  const { branch, can, settings } = useOrganization();
  const [waiting, setWaiting] = useState(false);
  const [open, setOpen] = useState<"receive" | "return" | Delivery | null>(null);
  const list = useOrgList("/goods-receipts", {
    query: { branch_id: branch.id, not_invoiced: waiting },
  });
  return (
    <Card>
      <CardHeader title="Deliveries">
        <div className="flex flex-wrap items-center gap-3">
          <Checkbox
            label="Only without an invoice"
            checked={waiting}
            onChange={(event) => setWaiting(event.target.checked)}
          />
          {can("purchasing.manage") && (
            <Button size="sm" variant="secondary" onClick={() => setOpen("return")}>
              Return to supplier
            </Button>
          )}
          {can("purchasing.receive") && (
            <Button size="sm" onClick={() => setOpen("receive")}>
              Receive goods
            </Button>
          )}
        </div>
      </CardHeader>
      <DataTable
        label="Deliveries"
        rowKey={(row) => row.id}
        empty="No deliveries yet"
        {...list}
        columns={[
          {
            header: "Delivery",
            cell: (row) => (
              <>
                <p className="font-medium">{row.supplier_name}</p>
                <p className="text-muted">
                  {row.number} · {formatDateTime(row.received_at, settings.timezone)}
                </p>
              </>
            ),
          },
          {
            header: "Items",
            secondary: true,
            cell: (row) => (
              <ul>
                {row.lines.slice(0, 3).map((line) => (
                  <li key={line.id}>
                    {line.label}: {formatNumber(line.quantity)}
                  </li>
                ))}
                {row.lines.length > 3 && (
                  <li className="text-muted">and {row.lines.length - 3} more</li>
                )}
              </ul>
            ),
          },
          {
            header: "Value",
            align: "right",
            cell: (row) => formatMoney(row.value, settings.currency),
          },
          {
            header: "Invoice",
            cell: (row) =>
              row.invoice_id ? (
                <Badge tone="good">Recorded</Badge>
              ) : can("purchasing.pay") ? (
                <Button size="sm" variant="secondary" onClick={() => setOpen(row)}>
                  Record invoice
                </Button>
              ) : (
                <Badge tone="warning">Waiting</Badge>
              ),
          },
        ]}
      />
      {open === "receive" && <ReceiveDialog onClose={() => setOpen(null)} />}
      {open === "return" && <ReturnDialog onClose={() => setOpen(null)} />}
      {open && typeof open === "object" && (
        <InvoiceDialog delivery={open} onClose={() => setOpen(null)} />
      )}
    </Card>
  );
}
