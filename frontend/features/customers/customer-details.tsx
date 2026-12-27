"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, Loading, Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { METHOD_NAMES, MONEY_METHODS } from "@/features/till/methods";
import { useOpenShift } from "@/features/till/use-open-shift";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney, toText } from "@/lib/money";
import { optionalText, positiveAmount } from "@/lib/validation";
import { CustomerDialog } from "./customer-dialog";

export function CustomerDetails({
  customerId,
  onClose,
}: {
  customerId: string;
  onClose: () => void;
}) {
  const { settings, can } = useOrganization();
  const [open, setOpen] = useState<"edit" | "pay" | "erase" | null>(null);
  const path = { customer_id: customerId };
  const customer = useOrgGet("/customers/{customer_id}", { path }, { enabled: open !== "erase" });
  const statement = useOrgList("/customers/{customer_id}/statement", { path });
  const erase = useOrgWrite("post", "/customers/{customer_id}/erase");
  const eraseForm = useZodForm(z.object({}), {});
  const money = (value: string) => formatMoney(value, settings.currency);
  if (customer.error && !customer.data) {
    return (
      <Dialog open onOpenChange={onClose} title="Customer">
        <ErrorState error={customer.error} />
      </Dialog>
    );
  }
  if (customer.data && open === "edit") {
    return <CustomerDialog customer={customer.data} onClose={() => setOpen(null)} />;
  }
  if (customer.data && open === "pay") {
    return (
      <PayDialog
        customerId={customerId}
        owed={customer.data.balance}
        onClose={() => setOpen(null)}
      />
    );
  }
  if (customer.data && open === "erase") {
    return (
      <FormDialog
        title={`Erase ${customer.data.name}?`}
        form={eraseForm}
        danger
        submitLabel="Erase for good"
        success="Personal details erased"
        onClose={onClose}
        onSubmit={() => erase.mutateAsync({ path })}
      >
        <Notice tone="warning">
          Their name, phone and other details are removed for good. Past sales stay in the books
          without a name.
        </Notice>
      </FormDialog>
    );
  }
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={customer.data?.name ?? "Customer"}
      description={customer.data?.phone ?? undefined}
    >
      {!customer.data ? (
        <Loading label="Loading customer" />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p>
              Owes <span className="font-semibold">{money(customer.data.balance)}</span>
              <span className="text-muted"> of {money(customer.data.credit_limit)} allowed</span>
            </p>
            <div className="flex gap-2">
              {can("customers.erase") && (
                <Button size="sm" variant="ghost" onClick={() => setOpen("erase")}>
                  Erase
                </Button>
              )}
              {can("customers.manage") && (
                <Button size="sm" variant="secondary" onClick={() => setOpen("edit")}>
                  Edit
                </Button>
              )}
              {can("sales.create") && fixed(customer.data.balance) > 0n && (
                <Button size="sm" onClick={() => setOpen("pay")}>
                  Take payment
                </Button>
              )}
            </div>
          </div>
          {customer.data.note && <p className="mb-4 text-sm">{customer.data.note}</p>}
          <DataTable
            label="Account history"
            rowKey={(row) => row.id}
            empty="Nothing bought on credit yet"
            {...statement}
            columns={[
              {
                header: "When",
                cell: (row) => formatDateTime(row.occurred_at, settings.timezone),
              },
              { header: "What", cell: (row) => row.description },
              { header: "Reference", secondary: true, cell: (row) => row.reference ?? "–" },
              { header: "Amount", align: "right", cell: (row) => money(row.amount) },
            ]}
          />
        </>
      )}
    </Dialog>
  );
}

const paySchema = z.object({
  amount: positiveAmount,
  method: z.enum(MONEY_METHODS),
  reference: optionalText(100),
});

function PayDialog({
  customerId,
  owed,
  onClose,
}: {
  customerId: string;
  owed: string;
  onClose: () => void;
}) {
  const { branch, settings } = useOrganization();
  const key = useOnceKey();
  const shift = useOpenShift();
  const pay = useOrgWrite("post", "/customers/{customer_id}/payments");
  const form = useZodForm(paySchema, {
    amount: toText(fixed(owed)),
    method: "cash",
    reference: "",
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Take payment"
      description={`They owe ${formatMoney(owed, settings.currency)}.`}
      form={form}
      success="Payment recorded"
      onClose={onClose}
      onSubmit={(values) =>
        pay.mutateAsync({
          key,
          path: { customer_id: customerId },
          body: { ...values, branch_id: branch.id, shift_id: shift?.id ?? null },
        })
      }
    >
      <Field label="Paid with">
        <Select {...form.register("method")}>
          {MONEY_METHODS.map((method) => (
            <option key={method} value={method}>
              {METHOD_NAMES[method]}
            </option>
          ))}
        </Select>
      </Field>
      <Field label={`Amount (${settings.currency})`} error={errors.amount?.message}>
        <Input inputMode="decimal" {...form.register("amount")} />
      </Field>
      <Field label="Transaction number" optional error={errors.reference?.message}>
        <Input {...form.register("reference")} />
      </Field>
    </FormDialog>
  );
}
