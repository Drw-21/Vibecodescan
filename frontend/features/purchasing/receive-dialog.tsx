"use client";

import { Trash2 } from "lucide-react";
import { useFieldArray } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { fixed, toText } from "@/lib/money";
import { amount, optionalAmount, optionalDate, optionalText } from "@/lib/validation";
import type { Order } from "./orders";
import { PackPicker } from "./pack-picker";
import { SupplierSelect } from "./supplier-select";

const schema = z
  .object({
    supplier_id: z.string().min(1, "Choose a supplier"),
    delivery_note: optionalText(100),
    lines: z
      .array(
        z.object({
          pack_id: z.string(),
          order_line_id: z.string(),
          label: z.string(),
          track: z.boolean(),
          quantity: amount,
          unit_cost: optionalAmount,
          batch_number: optionalText(60),
          expiry_date: optionalDate,
        }),
      )
      .min(1, "Add at least one item"),
  })
  .superRefine(({ lines }, context) => {
    const problem = (index: number, field: string, message: string) =>
      context.addIssue({ code: "custom", path: ["lines", index, field], message });
    if (lines.length > 0 && lines.every((line) => fixed(line.quantity) === 0n)) {
      problem(0, "quantity", "Enter what arrived");
    }
    lines.forEach((line, index) => {
      if (fixed(line.quantity) === 0n) return;
      if (line.track && !line.batch_number)
        problem(index, "batch_number", "Enter the batch number");
      if (!line.order_line_id && line.unit_cost === null) {
        problem(index, "unit_cost", "Enter the cost");
      }
    });
  });

export function ReceiveDialog({ order, onClose }: { order?: Order; onClose: () => void }) {
  const { branch, settings, can } = useOrganization();
  const key = useOnceKey();
  const receive = useOrgWrite("post", "/goods-receipts");
  const form = useZodForm(schema, {
    supplier_id: order?.supplier_id ?? "",
    delivery_note: "",
    lines:
      order?.lines
        .filter((line) => fixed(line.received) < fixed(line.quantity))
        .map((line) => ({
          pack_id: line.pack_id,
          order_line_id: line.id,
          label: line.label,
          track: line.track_batches,
          quantity: toText(fixed(line.quantity) - fixed(line.received)),
          unit_cost: line.unit_cost === null ? "" : toText(fixed(line.unit_cost)),
          batch_number: "",
          expiry_date: "",
        })) ?? [],
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={order ? `Receive ${order.number}` : "Receive goods"}
      description="Count what arrived. Stock goes up when you save. Enter 0 for items that did not come."
      size="lg"
      form={form}
      submitLabel="Add to stock"
      success="Goods received"
      onClose={onClose}
      onSubmit={(values) =>
        receive.mutateAsync({
          key,
          body: {
            supplier_id: values.supplier_id,
            branch_id: order?.branch_id ?? branch.id,
            order_id: order?.id ?? null,
            delivery_note: values.delivery_note,
            lines: values.lines
              .filter((line) => fixed(line.quantity) > 0n)
              .map((line) => ({
                pack_id: line.pack_id,
                order_line_id: line.order_line_id || null,
                quantity: line.quantity,
                unit_cost: line.unit_cost,
                batch_number: line.batch_number,
                expiry_date: line.expiry_date,
              })),
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {!order && (
          <Field label="Supplier" error={errors.supplier_id?.message}>
            <SupplierSelect {...form.register("supplier_id")} />
          </Field>
        )}
        <Field label="Delivery note number" optional error={errors.delivery_note?.message}>
          <Input {...form.register("delivery_note")} />
        </Field>
      </div>
      {!order && (
        <PackPicker
          onPick={(pack) =>
            lines.append({
              pack_id: pack.id,
              order_line_id: "",
              label: pack.label,
              track: pack.track_batches,
              quantity: "1",
              unit_cost: "",
              batch_number: "",
              expiry_date: "",
            })
          }
        />
      )}
      {errors.lines?.message && <p className="text-sm text-danger">{errors.lines.message}</p>}
      <ul className="space-y-3">
        {lines.fields.map((line, index) => {
          const problems = errors.lines?.[index];
          const readOnlyCost = line.order_line_id !== "" && !can("purchasing.manage");
          return (
            <li key={line.id} className="rounded-control bg-canvas p-3">
              <div className="mb-2 flex items-center justify-between">
                <p className="text-sm font-medium">{line.label}</p>
                {!order && (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="size-8"
                    aria-label={`Remove ${line.label}`}
                    onClick={() => lines.remove(index)}
                  >
                    <Trash2 className="size-4" aria-hidden />
                  </Button>
                )}
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Field label="Arrived" error={problems?.quantity?.message}>
                  <Input inputMode="decimal" {...form.register(`lines.${index}.quantity`)} />
                </Field>
                {!readOnlyCost && (
                  <Field
                    label={`Cost each (${settings.currency})`}
                    error={problems?.unit_cost?.message}
                  >
                    <Input inputMode="decimal" {...form.register(`lines.${index}.unit_cost`)} />
                  </Field>
                )}
                {line.track && (
                  <>
                    <Field label="Batch number" error={problems?.batch_number?.message}>
                      <Input {...form.register(`lines.${index}.batch_number`)} />
                    </Field>
                    <Field label="Expiry date" error={problems?.expiry_date?.message}>
                      <Input type="date" {...form.register(`lines.${index}.expiry_date`)} />
                    </Field>
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </FormDialog>
  );
}
