"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/dates";
import { formatMoney, formatNumber } from "@/lib/money";
import { OrderDialog } from "./order-dialog";
import { ReceiveDialog } from "./receive-dialog";

export type Order = OrgResult<"get", "/purchase-orders/{order_id}">;

const STATUS: Record<string, React.ReactNode> = {
  draft: <Badge>Draft</Badge>,
  ordered: <Badge tone="info">Ordered</Badge>,
  part_received: <Badge tone="warning">Partly arrived</Badge>,
  received: <Badge tone="good">Arrived</Badge>,
  cancelled: <Badge>Cancelled</Badge>,
};

export function Orders() {
  const { branch, can, settings } = useOrganization();
  const list = useOrgList("/purchase-orders", { query: { branch_id: branch.id } });
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader title="Orders">
        {can("purchasing.manage") && (
          <Button size="sm" onClick={() => setAdding(true)}>
            New order
          </Button>
        )}
      </CardHeader>
      <DataTable
        label="Orders"
        rowKey={(row) => row.id}
        empty="No orders yet"
        {...list}
        columns={[
          {
            header: "Order",
            cell: (row) => (
              <Button variant="link" size="inline" onClick={() => setShown(row.id)}>
                {row.number}
              </Button>
            ),
          },
          { header: "Supplier", cell: (row) => row.supplier_name },
          { header: "Expected", secondary: true, cell: (row) => formatDate(row.expected_on) },
          {
            header: "Total",
            align: "right",
            secondary: true,
            cell: (row) => formatMoney(row.total, settings.currency),
          },
          { header: "Status", cell: (row) => STATUS[row.status] },
        ]}
      />
      {adding && <OrderDialog onClose={() => setAdding(false)} />}
      {shown && <OrderDetails orderId={shown} onClose={() => setShown(null)} />}
    </Card>
  );
}

function OrderDetails({ orderId, onClose }: { orderId: string; onClose: () => void }) {
  const { can, settings } = useOrganization();
  const notify = useToast();
  const path = { order_id: orderId };
  const order = useOrgGet("/purchase-orders/{order_id}", { path }).data;
  const place = useOrgWrite("post", "/purchase-orders/{order_id}/place");
  const close = useOrgWrite("post", "/purchase-orders/{order_id}/close");
  const [open, setOpen] = useState<"edit" | "receive" | null>(null);
  const report = (message: string) => ({
    onSuccess: () => notify(message),
    onError: (error: Error) => notify(error.message, "error"),
  });
  if (!order) return null;
  if (open === "edit") return <OrderDialog order={order} onClose={() => setOpen(null)} />;
  if (open === "receive") return <ReceiveDialog order={order} onClose={onClose} />;
  const waiting = order.status === "ordered" || order.status === "part_received";
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`${order.number}, ${order.supplier_name}`}
      description={
        order.ordered_at
          ? `Ordered ${formatDateTime(order.ordered_at, settings.timezone)}`
          : "Not sent to the supplier yet"
      }
    >
      <div className="mb-3 flex flex-wrap items-center gap-3">
        {STATUS[order.status]}
        {order.expected_on && (
          <span className="text-sm">Expected {formatDate(order.expected_on)}</span>
        )}
        {order.note && <span className="text-sm text-muted">{order.note}</span>}
      </div>
      <DataTable
        label="Ordered items"
        rows={order.lines}
        rowKey={(row) => row.id}
        empty="No items"
        columns={[
          { header: "Item", cell: (row) => row.label },
          { header: "Ordered", align: "right", cell: (row) => formatNumber(row.quantity) },
          { header: "Arrived", align: "right", cell: (row) => formatNumber(row.received) },
          {
            header: "Cost",
            align: "right",
            cell: (row) => formatMoney(row.unit_cost, settings.currency),
          },
        ]}
      />
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        {can("purchasing.manage") && (waiting || order.status === "draft") && (
          <Button
            variant="secondary"
            disabled={close.isPending}
            onClick={() => close.mutate({ path }, report("Order closed"))}
          >
            {order.status === "part_received" ? "Stop waiting for the rest" : "Cancel order"}
          </Button>
        )}
        {can("purchasing.manage") && order.status === "draft" && (
          <>
            <Button variant="secondary" onClick={() => setOpen("edit")}>
              Edit
            </Button>
            <Button
              busy={place.isPending}
              onClick={() => place.mutate({ path }, report("Marked as ordered"))}
            >
              Mark as ordered
            </Button>
          </>
        )}
        {can("purchasing.receive") && waiting && (
          <Button onClick={() => setOpen("receive")}>Receive goods</Button>
        )}
      </div>
    </Dialog>
  );
}
