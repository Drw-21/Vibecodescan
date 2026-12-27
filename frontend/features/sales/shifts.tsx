"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Card } from "@/components/ui/layout";
import { ShiftTotals } from "@/features/till/close-till";
import type { Shift } from "@/features/till/till-screen";
import { useOrganization, useOrgGet, useOrgList } from "@/hooks/use-organization";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";

export function Shifts() {
  const { branch, settings } = useOrganization();
  const list = useOrgList("/shifts", { query: { branch_id: branch.id } });
  const devices = useOrgGet("/devices");
  const [shown, setShown] = useState<Shift | null>(null);
  const till = (id: string) => devices.data?.find((device) => device.id === id)?.name ?? "Till";
  return (
    <Card>
      <DataTable
        label="Till shifts"
        rowKey={(row) => row.id}
        empty="No till has been opened yet"
        {...list}
        columns={[
          {
            header: "Till",
            cell: (row) => (
              <Button variant="link" size="inline" onClick={() => setShown(row)}>
                {till(row.device_id)}
              </Button>
            ),
          },
          { header: "Opened", cell: (row) => formatDateTime(row.opened_at, settings.timezone) },
          {
            header: "Closed",
            secondary: true,
            cell: (row) =>
              row.closed_at ? (
                formatDateTime(row.closed_at, settings.timezone)
              ) : (
                <Badge tone="good">Open</Badge>
              ),
          },
          {
            header: "Difference",
            align: "right",
            cell: (row) =>
              row.difference === null ? (
                "–"
              ) : (
                <span className={fixed(row.difference) === 0n ? "" : "text-danger"}>
                  {formatMoney(row.difference, settings.currency)}
                </span>
              ),
          },
        ]}
      />
      {shown && (
        <Dialog
          open
          onOpenChange={(open) => !open && setShown(null)}
          title={till(shown.device_id)}
          description={shown.note ?? undefined}
        >
          <ShiftTotals shift={shown} />
        </Dialog>
      )}
    </Card>
  );
}
