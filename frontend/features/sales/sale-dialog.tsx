"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, Loading } from "@/components/ui/feedback";
import { METHOD_NAMES } from "@/features/till/methods";
import { PrintReceipt, Receipt } from "@/features/till/receipt";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";
import { RefundDialog } from "./refund-dialog";

export function SaleDialog({ saleId, onClose }: { saleId: string; onClose: () => void }) {
  const { settings, can } = useOrganization();
  const [refunding, setRefunding] = useState(false);
  const path = { sale_id: saleId };
  const sale = useOrgGet("/sales/{sale_id}", { path });
  const returns = useOrgGet("/sales/{sale_id}/returns", { path });
  if (refunding && sale.data) {
    return <RefundDialog sale={sale.data} onClose={() => setRefunding(false)} />;
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={sale.data?.number ?? "Sale"}>
      {sale.error && !sale.data ? (
        <ErrorState error={sale.error} retry={() => void sale.refetch()} />
      ) : !sale.data ? (
        <Loading label="Loading sale" />
      ) : (
        <>
          <div className="rounded-control border border-line p-4">
            <Receipt sale={sale.data} />
          </div>
          {returns.data?.map((item) => (
            <div key={item.id} className="mt-3 rounded-control bg-warning-soft p-3 text-sm">
              <p className="font-medium">
                {item.number}: {formatMoney(item.total, settings.currency)} returned
              </p>
              <p>
                {formatDateTime(item.occurred_at, settings.timezone)}. {item.reason}.{" "}
                {item.payments.map((payment) => METHOD_NAMES[payment.method]).join(", ")}
              </p>
            </div>
          ))}
          <div className="mt-4 flex justify-end gap-2">
            <PrintReceipt sale={sale.data} />
            {can("sales.create") && fixed(sale.data.returned_total) < fixed(sale.data.total) && (
              <Button variant="secondary" onClick={() => setRefunding(true)}>
                Return items
              </Button>
            )}
          </div>
        </>
      )}
    </Dialog>
  );
}
