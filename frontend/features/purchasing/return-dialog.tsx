"use client";

import { useState } from "react";
import { z } from "zod";
import { Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { BatchSelect } from "@/features/stock/batch-select";
import { ItemPicker, type StockItem } from "@/features/stock/item-picker";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { amount, positiveAmount, requiredText } from "@/lib/validation";
import { SupplierSelect } from "./supplier-select";

const schema = z.object({
  supplier_id: z.string().min(1, "Choose a supplier"),
  variant_id: z.string().min(1, "Choose an item"),
  batch_id: z.string(),
  quantity: positiveAmount,
  credit: amount,
  tax: amount,
  reason: requiredText("Give a reason", 500),
});

export function ReturnDialog({ onClose }: { onClose: () => void }) {
  const { branch, settings } = useOrganization();
  const key = useOnceKey();
  const [item, setItem] = useState<StockItem | null>(null);
  const send = useOrgWrite("post", "/purchase-returns");
  const form = useZodForm(schema, {
    supplier_id: "",
    variant_id: "",
    batch_id: "",
    quantity: "",
    credit: "",
    tax: "0",
    reason: "",
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Return goods to a supplier"
      description={`From ${branch.name}. Stock goes down, and so does what you owe them.`}
      form={form}
      submitLabel="Return goods"
      success="Return recorded"
      onClose={onClose}
      onSubmit={(values) =>
        send.mutateAsync({
          key,
          body: { ...values, batch_id: values.batch_id || null, branch_id: branch.id },
        })
      }
    >
      <Field label="Supplier" error={errors.supplier_id?.message}>
        <SupplierSelect {...form.register("supplier_id")} />
      </Field>
      <div>
        <ItemPicker
          branchId={branch.id}
          onPick={(picked) => {
            setItem(picked);
            form.setValue("variant_id", picked.id, { shouldValidate: true });
            form.setValue("batch_id", "");
          }}
        />
        <p className={errors.variant_id ? "mt-1 text-sm text-danger" : "mt-1 text-sm font-medium"}>
          {errors.variant_id?.message ?? item?.label}
        </p>
      </div>
      {item?.track_batches && (
        <Field label="Batch">
          <BatchSelect branchId={branch.id} variantId={item.id} {...form.register("batch_id")} />
        </Field>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label={item ? `Quantity (${item.unit})` : "Quantity"}
          error={errors.quantity?.message}
        >
          <Input inputMode="decimal" {...form.register("quantity")} />
        </Field>
        <Field
          label={`Taken off the bill (${settings.currency})`}
          hint={settings.tax_registered ? "Without tax" : undefined}
          error={errors.credit?.message}
        >
          <Input inputMode="decimal" {...form.register("credit")} />
        </Field>
        {settings.tax_registered && (
          <Field label={`Tax on it (${settings.currency})`} error={errors.tax?.message}>
            <Input inputMode="decimal" {...form.register("tax")} />
          </Field>
        )}
      </div>
      <Field label="Reason" error={errors.reason?.message}>
        <Input {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
