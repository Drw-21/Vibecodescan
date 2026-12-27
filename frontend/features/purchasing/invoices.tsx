"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";
import { requiredText } from "@/lib/validation";
import { PayDialog } from "./pay-dialog";

type Invoice = OrgResult<"get", "/supplier-invoices">["items"][number];

export function Invoices() {
  const { settings } = useOrganization();
  const [unpaid, setUnpaid] = useState(true);
  const [paying, setPaying] = useState<Invoice | null>(null);
  const [cancelling, setCancelling] = useState<Invoice | null>(null);
  const list = useOrgList("/supplier-invoices", { query: { unpaid_only: unpaid } });
  const now = today(settings.timezone);
  return (
    <Card>
      <CardHeader title="Invoices from suppliers">
        <Checkbox
          label="Only unpaid"
          checked={unpaid}
          onChange={(event) => setUnpaid(event.target.checked)}
        />
      </CardHeader>
      <DataTable
        label="Invoices"
        rowKey={(row) => row.id}
        empty={unpaid ? "Nothing to pay" : "No invoices yet"}
        emptyHint="Record an invoice from the Deliveries tab."
        {...list}
        columns={[
          {
            header: "Invoice",
            cell: (row) => (
              <>
                <p className="font-medium">{row.supplier_name}</p>
                <p className="text-muted">
                  {row.reference} · {formatDate(row.invoice_date)}
                </p>
              </>
            ),
          },
          {
            header: "Pay by",
            cell: (row) => (
              <span
                className={row.due_date < now && fixed(row.outstanding) > 0n ? "text-danger" : ""}
              >
                {formatDate(row.due_date)}
              </span>
            ),
          },
          {
            header: "Total",
            align: "right",
            secondary: true,
            cell: (row) => formatMoney(row.total, settings.currency),
          },
          {
            header: "Still to pay",
            align: "right",
            cell: (row) => formatMoney(row.outstanding, settings.currency),
          },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              row.cancelled_at ? (
                <Badge>Cancelled</Badge>
              ) : (
                <div className="flex justify-end gap-2">
                  <Button size="sm" variant="ghost" onClick={() => setCancelling(row)}>
                    Cancel
                  </Button>
                  {fixed(row.outstanding) > 0n && (
                    <Button size="sm" onClick={() => setPaying(row)}>
                      Pay
                    </Button>
                  )}
                </div>
              ),
          },
        ]}
      />
      {paying && (
        <PayDialog
          supplier={{ id: paying.supplier_id, name: paying.supplier_name }}
          amount={paying.outstanding}
          onClose={() => setPaying(null)}
        />
      )}
      {cancelling && <CancelDialog invoice={cancelling} onClose={() => setCancelling(null)} />}
    </Card>
  );
}

const cancelSchema = z.object({ reason: requiredText("Give a reason", 500) });

function CancelDialog({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const cancel = useOrgWrite("post", "/supplier-invoices/{invoice_id}/cancel");
  const form = useZodForm(cancelSchema, { reason: "" });
  return (
    <FormDialog
      title={`Cancel invoice ${invoice.reference}?`}
      description="The delivery stays in stock and waits for a correct invoice."
      form={form}
      danger
      submitLabel="Cancel invoice"
      success="Invoice cancelled"
      onClose={onClose}
      onSubmit={(body) => cancel.mutateAsync({ path: { invoice_id: invoice.id }, body })}
    >
      <Field label="Reason" error={form.formState.errors.reason?.message}>
        <Input autoFocus {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
