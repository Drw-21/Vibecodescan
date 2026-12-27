"use client";

import { useWatch } from "react-hook-form";
import { z } from "zod";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { METHOD_NAMES, MONEY_METHODS } from "@/features/till/methods";
import { useOpenShift } from "@/features/till/use-open-shift";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { fixed, toText } from "@/lib/money";
import { optionalText, positiveAmount } from "@/lib/validation";

const schema = z.object({
  amount: positiveAmount,
  method: z.enum(MONEY_METHODS),
  reference: optionalText(100),
  from_till: z.boolean(),
});

export function PayDialog({
  supplier,
  amount,
  onClose,
}: {
  supplier: { id: string; name: string };
  amount: string;
  onClose: () => void;
}) {
  const { branch, settings } = useOrganization();
  const key = useOnceKey();
  const shift = useOpenShift();
  const pay = useOrgWrite("post", "/supplier-payments");
  const form = useZodForm(schema, {
    amount: toText(fixed(amount)),
    method: "bank",
    reference: "",
    from_till: false,
  });
  const { errors } = form.formState;
  const cash = useWatch({ control: form.control, name: "method" }) === "cash";
  return (
    <FormDialog
      title={`Pay ${supplier.name}`}
      description="Records a payment you make yourself. BusinessOS does not send money."
      form={form}
      success="Payment recorded"
      onClose={onClose}
      onSubmit={({ from_till, ...values }) =>
        pay.mutateAsync({
          key,
          body: {
            ...values,
            supplier_id: supplier.id,
            branch_id: branch.id,
            shift_id: cash && from_till ? (shift?.id ?? null) : null,
          },
        })
      }
    >
      <Field label={`Amount (${settings.currency})`} error={errors.amount?.message}>
        <Input inputMode="decimal" {...form.register("amount")} />
      </Field>
      <Field label="Paid with">
        <Select {...form.register("method")}>
          {MONEY_METHODS.map((method) => (
            <option key={method} value={method}>
              {METHOD_NAMES[method]}
            </option>
          ))}
        </Select>
      </Field>
      {cash && shift && (
        <Checkbox label="Taken from this till's drawer" {...form.register("from_till")} />
      )}
      <Field label="Transaction number" optional error={errors.reference?.message}>
        <Input {...form.register("reference")} />
      </Field>
    </FormDialog>
  );
}
