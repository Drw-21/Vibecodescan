"use client";

import { z } from "zod";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { fixed, toText } from "@/lib/money";
import { amount, optionalText, requiredText } from "@/lib/validation";

type Customer = OrgResult<"get", "/customers/{customer_id}">;

const schema = z.object({
  name: requiredText("Enter a name"),
  phone: optionalText(50),
  email: z
    .union([z.literal(""), z.email("Enter a valid email address")])
    .transform((value) => value || null),
  tax_number: optionalText(50),
  address: optionalText(500),
  note: optionalText(1000),
  credit_limit: amount,
});

export function CustomerDialog({
  customer,
  onClose,
  onSaved,
}: {
  customer?: Customer;
  onClose: () => void;
  onSaved?: (customer: Customer) => void;
}) {
  const { settings, can } = useOrganization();
  const key = useOnceKey();
  const create = useOrgWrite("post", "/customers");
  const update = useOrgWrite("patch", "/customers/{customer_id}");
  const form = useZodForm(schema, {
    name: customer?.name ?? "",
    phone: customer?.phone ?? "",
    email: customer?.email ?? "",
    tax_number: customer?.tax_number ?? "",
    address: customer?.address ?? "",
    note: customer?.note ?? "",
    credit_limit: toText(fixed(customer?.credit_limit ?? "0")),
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={customer ? "Edit customer" : "New customer"}
      form={form}
      success="Customer saved"
      onClose={onClose}
      onSubmit={async (body) => {
        const saved = customer
          ? await update.mutateAsync({ path: { customer_id: customer.id }, body })
          : await create.mutateAsync({ key, body });
        onSaved?.(saved);
      }}
    >
      <Field label="Name" error={errors.name?.message}>
        <Input autoFocus {...form.register("name")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Phone" optional error={errors.phone?.message}>
          <Input type="tel" {...form.register("phone")} />
        </Field>
        <Field label="Email" optional error={errors.email?.message}>
          <Input type="email" {...form.register("email")} />
        </Field>
        <Field label="Tax number (TIN)" optional error={errors.tax_number?.message}>
          <Input {...form.register("tax_number")} />
        </Field>
        <Field
          label={`May owe up to (${settings.currency})`}
          hint="0 means no credit"
          error={errors.credit_limit?.message}
        >
          <Input
            inputMode="decimal"
            readOnly={!can("sales.override")}
            {...form.register("credit_limit")}
          />
        </Field>
      </div>
      <Field label="Address" optional error={errors.address?.message}>
        <Input {...form.register("address")} />
      </Field>
      <Field label="Note" optional error={errors.note?.message}>
        <Textarea {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}
