"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useFieldArray, useWatch } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { callOrg } from "@/lib/api";
import { fixed, formatMoney, isNumber, multiply, sum, toText } from "@/lib/money";
import { amount, optionalDate, optionalText, positiveAmount } from "@/lib/validation";
import type { Order } from "./orders";
import { PackPicker, type PackOption } from "./pack-picker";
import { SupplierSelect } from "./supplier-select";

const schema = z.object({
  supplier_id: z.string().min(1, "Choose a supplier"),
  expected_on: optionalDate,
  note: optionalText(500),
  lines: z
    .array(
      z.object({
        pack_id: z.string(),
        label: z.string(),
        quantity: positiveAmount,
        unit_cost: amount,
      }),
    )
    .min(1, "Add at least one item"),
});

export function OrderDialog({ order, onClose }: { order?: Order; onClose: () => void }) {
  const { id, branch, settings, can } = useOrganization();
  const key = useOnceKey();
  const create = useOrgWrite("post", "/purchase-orders");
  const replace = useOrgWrite("put", "/purchase-orders/{order_id}");
  const [repeated, setRepeated] = useState<string | null>(null);
  const form = useZodForm(schema, {
    supplier_id: order?.supplier_id ?? "",
    expected_on: order?.expected_on ?? "",
    note: order?.note ?? "",
    lines:
      order?.lines.map((line) => ({
        pack_id: line.pack_id,
        label: line.label,
        quantity: toText(fixed(line.quantity)),
        unit_cost: toText(fixed(line.unit_cost ?? "0")),
      })) ?? [],
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const values = useWatch({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  const total = sum(
    values.map((line) =>
      isNumber(line.quantity) && isNumber(line.unit_cost)
        ? multiply(fixed(line.quantity), fixed(line.unit_cost))
        : 0n,
    ),
  );
  const add = async (pack: PackOption) => {
    if (form.getValues("lines").some((line) => line.pack_id === pack.id)) {
      setRepeated(`${pack.label} is already in this order.`);
      return;
    }
    setRepeated(null);
    // Suggest what it cost last time, if this person may see costs and there was a last time.
    const last = can("costs.view")
      ? await callOrg("get", id, "/variants/{variant_id}/supplier-prices", {
          path: { variant_id: pack.variant_id },
        }).catch(() => [])
      : [];
    const cost = last[0] ? toText(multiply(fixed(last[0].unit_cost), fixed(pack.units))) : "";
    lines.append({ pack_id: pack.id, label: pack.label, quantity: "1", unit_cost: cost });
  };
  return (
    <FormDialog
      title={order ? `Edit ${order.number}` : "New order"}
      description="Saved as a draft. Mark it as ordered when you send it to the supplier."
      size="lg"
      form={form}
      success="Order saved"
      onClose={onClose}
      onSubmit={({ lines: items, ...rest }) => {
        const body = {
          ...rest,
          branch_id: order?.branch_id ?? branch.id,
          lines: items.map(({ pack_id, quantity, unit_cost }) => ({
            pack_id,
            quantity,
            unit_cost,
          })),
        };
        return order
          ? replace.mutateAsync({ path: { order_id: order.id }, body })
          : create.mutateAsync({ key, body });
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Supplier" error={errors.supplier_id?.message}>
          <SupplierSelect {...form.register("supplier_id")} />
        </Field>
        <Field label="Expected on" optional error={errors.expected_on?.message}>
          <Input type="date" {...form.register("expected_on")} />
        </Field>
      </div>
      <PackPicker onPick={(pack) => void add(pack)} />
      {(repeated ?? errors.lines?.message) && (
        <p className="text-sm text-danger">{repeated ?? errors.lines?.message}</p>
      )}
      <ul className="space-y-3">
        {lines.fields.map((line, index) => (
          <li key={line.id} className="grid grid-cols-[1fr_1fr_auto] items-end gap-3">
            <p className="col-span-3 -mb-1 text-sm font-medium">{line.label}</p>
            <Field label="Quantity" error={errors.lines?.[index]?.quantity?.message}>
              <Input inputMode="decimal" {...form.register(`lines.${index}.quantity`)} />
            </Field>
            <Field
              label={`Cost each (${settings.currency})`}
              error={errors.lines?.[index]?.unit_cost?.message}
            >
              <Input inputMode="decimal" {...form.register(`lines.${index}.unit_cost`)} />
            </Field>
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Remove ${line.label}`}
              onClick={() => lines.remove(index)}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
      <Field label="Note" optional error={errors.note?.message}>
        <Input {...form.register("note")} />
      </Field>
      <p className="text-right font-semibold">Total: {formatMoney(total, settings.currency)}</p>
    </FormDialog>
  );
}
