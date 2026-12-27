"use client";

import { useState } from "react";
import { useWatch } from "react-hook-form";
import { z } from "zod";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { today } from "@/lib/dates";
import { fixed, formatMoney, isNumber, sum, toText } from "@/lib/money";
import { amount, optionalDate, requiredText } from "@/lib/validation";
import type { Delivery } from "./deliveries";

const schema = z.object({
  reference: requiredText("Enter the number on the invoice", 100),
  invoice_date: z.string().min(1, "Enter the date"),
  due_date: optionalDate,
  net: amount,
  tax: amount,
});

export function InvoiceDialog({ delivery, onClose }: { delivery: Delivery; onClose: () => void }) {
  const { settings } = useOrganization();
  const key = useOnceKey();
  const create = useOrgWrite("post", "/supplier-invoices");
  // One invoice often covers several deliveries.
  const others = useOrgGet("/goods-receipts", {
    query: {
      branch_id: delivery.branch_id,
      supplier_id: delivery.supplier_id,
      not_invoiced: true,
      limit: 50,
    },
  });
  const [chosen, setChosen] = useState<string[]>([delivery.id]);
  const deliveries = others.data?.items ?? [delivery];
  const value = sum(
    deliveries.filter((row) => chosen.includes(row.id)).map((row) => fixed(row.value ?? "0")),
  );
  const form = useZodForm(schema, {
    reference: "",
    invoice_date: today(settings.timezone),
    due_date: "",
    net: toText(value),
    tax: "0",
  });
  const { errors } = form.formState;
  const [net, tax] = useWatch({ control: form.control, name: ["net", "tax"] });
  const valid = isNumber(net) && isNumber(tax);
  const difference = valid ? fixed(net) - value : 0n;
  const choose = (id: string, checked: boolean) => {
    const next = checked ? [...chosen, id] : chosen.filter((item) => item !== id);
    setChosen(next);
    form.setValue(
      "net",
      toText(
        sum(
          deliveries.filter((row) => next.includes(row.id)).map((row) => fixed(row.value ?? "0")),
        ),
      ),
    );
  };
  return (
    <FormDialog
      title={`Invoice from ${delivery.supplier_name}`}
      form={form}
      success="Invoice recorded"
      onClose={onClose}
      onSubmit={(values) =>
        create.mutateAsync({
          key,
          body: { ...values, supplier_id: delivery.supplier_id, receipt_ids: chosen },
        })
      }
    >
      {deliveries.length > 1 && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">Deliveries on this invoice</legend>
          {deliveries.map((row) => (
            <Checkbox
              key={row.id}
              label={`${row.number}, ${formatMoney(row.value, settings.currency)}`}
              checked={chosen.includes(row.id)}
              disabled={chosen.length === 1 && chosen[0] === row.id}
              onChange={(event) => choose(row.id, event.target.checked)}
            />
          ))}
        </fieldset>
      )}
      <Field label="Invoice number" error={errors.reference?.message}>
        <Input autoFocus {...form.register("reference")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Invoice date" error={errors.invoice_date?.message}>
          <Input type="date" {...form.register("invoice_date")} />
        </Field>
        <Field
          label="Pay by"
          optional
          hint="Empty uses the supplier's usual terms"
          error={errors.due_date?.message}
        >
          <Input type="date" {...form.register("due_date")} />
        </Field>
        <Field
          label={`${settings.tax_registered ? "Amount before tax" : "Amount"} (${settings.currency})`}
          error={errors.net?.message}
        >
          <Input inputMode="decimal" {...form.register("net")} />
        </Field>
        {settings.tax_registered && (
          <Field label={`Tax (${settings.currency})`} error={errors.tax?.message}>
            <Input inputMode="decimal" {...form.register("tax")} />
          </Field>
        )}
      </div>
      {difference !== 0n && (
        <p role="status" className="text-sm text-warning">
          This is {formatMoney(difference < 0n ? -difference : difference, settings.currency)}{" "}
          {difference > 0n ? "more" : "less"} than the goods were recorded at. The difference goes
          to “Purchase price differences”.
        </p>
      )}
    </FormDialog>
  );
}
