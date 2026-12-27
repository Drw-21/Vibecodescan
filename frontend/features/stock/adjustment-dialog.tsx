"use client";

import { Trash2 } from "lucide-react";
import { useFieldArray } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { fixed, formatNumber } from "@/lib/money";
import { amount, optionalAmount, optionalDate } from "@/lib/validation";
import { BatchSelect } from "./batch-select";
import { ItemPicker } from "./item-picker";
import { ADDING_KINDS, REMOVAL_KINDS } from "./kinds";

export type Mode = "add" | "remove" | "count";
type Kind = keyof typeof ADDING_KINDS | keyof typeof REMOVAL_KINDS;

const TITLES: Record<Mode, string> = {
  add: "Add stock",
  remove: "Remove stock",
  count: "Count stock",
};

const schema = z
  .object({
    mode: z.enum(["add", "remove", "count"]),
    kind: z.string(),
    reason: z.string().trim().max(500),
    lines: z
      .array(
        z.object({
          variant_id: z.string(),
          label: z.string(),
          unit: z.string(),
          recorded: z.string(),
          track: z.boolean(),
          quantity: amount,
          batch_id: z.string(),
          batch_number: z.string().trim().max(60),
          expiry_date: optionalDate,
          unit_cost: optionalAmount,
        }),
      )
      .min(1, "Add at least one item"),
  })
  .superRefine(({ mode, kind, reason, lines }, context) => {
    const problem = (path: (string | number)[], message: string) =>
      context.addIssue({ code: "custom", path, message });
    if (mode !== "count" && kind !== "opening" && !reason) problem(["reason"], "Give a reason");
    lines.forEach((line, index) => {
      if (mode !== "count" && fixed(line.quantity) <= 0n) {
        problem(["lines", index, "quantity"], "Enter more than zero");
      }
      if (kind === "opening" && mode === "add" && line.unit_cost === null) {
        problem(["lines", index, "unit_cost"], "Enter the cost");
      }
      if (line.track && mode === "add" && !line.batch_number) {
        problem(["lines", index, "batch_number"], "Enter the batch number");
      }
      if (line.track && mode !== "add" && !line.batch_id) {
        problem(["lines", index, "batch_id"], "Choose a batch");
      }
    });
  });

export function AdjustmentDialog({ mode, onClose }: { mode: Mode; onClose: () => void }) {
  const { branch, can, settings } = useOrganization();
  const key = useOnceKey();
  const adjust = useOrgWrite("post", "/stock/adjustments");
  const count = useOrgWrite("post", "/stock/counts");
  const kinds = mode === "add" ? ADDING_KINDS : REMOVAL_KINDS;
  const form = useZodForm(schema, {
    mode,
    kind: Object.keys(kinds)[0] ?? "",
    reason: "",
    lines: [],
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={TITLES[mode]}
      description={
        can("stock.approve")
          ? `At ${branch.name}.`
          : `At ${branch.name}. A manager must approve it before stock changes.`
      }
      size="lg"
      form={form}
      success={can("stock.approve") ? "Stock updated" : "Sent for approval"}
      onClose={onClose}
      onSubmit={(values) => {
        const reason = values.reason || null;
        if (mode === "count") {
          return count.mutateAsync({
            key,
            body: {
              branch_id: branch.id,
              reason,
              lines: values.lines.map((line) => ({
                variant_id: line.variant_id,
                batch_id: line.batch_id || null,
                counted: line.quantity,
              })),
            },
          });
        }
        return adjust.mutateAsync({
          key,
          body: {
            branch_id: branch.id,
            kind: values.kind as Kind,
            reason,
            lines: values.lines.map((line) =>
              mode === "add"
                ? {
                    variant_id: line.variant_id,
                    quantity: line.quantity,
                    batch_number: line.batch_number || null,
                    expiry_date: line.expiry_date,
                    unit_cost: line.unit_cost,
                  }
                : {
                    variant_id: line.variant_id,
                    quantity: line.quantity,
                    batch_id: line.batch_id || null,
                  },
            ),
          },
        });
      }}
    >
      {mode !== "count" && (
        <Field label="Why?">
          <Select {...form.register("kind")}>
            {Object.entries(kinds).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      )}
      <ItemPicker
        branchId={branch.id}
        onPick={(item) =>
          lines.append({
            variant_id: item.id,
            label: item.label,
            unit: item.unit,
            recorded: item.on_hand,
            track: item.track_batches,
            quantity: "",
            batch_id: "",
            batch_number: "",
            expiry_date: "",
            unit_cost: "",
          })
        }
      />
      {errors.lines?.root?.message && (
        <p className="text-sm text-danger">{errors.lines.root.message}</p>
      )}
      {typeof errors.lines?.message === "string" && (
        <p className="text-sm text-danger">{errors.lines.message}</p>
      )}
      <ul className="space-y-3">
        {lines.fields.map((line, index) => {
          const problems = errors.lines?.[index];
          return (
            <li key={line.id} className="rounded-control bg-canvas p-3">
              <div className="mb-2 flex items-center justify-between gap-3">
                <p className="text-sm font-medium">
                  {line.label}{" "}
                  <span className="font-normal text-muted">
                    ({formatNumber(line.recorded)} {line.unit} recorded)
                  </span>
                </p>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-8"
                  aria-label={`Remove ${line.label}`}
                  onClick={() => lines.remove(index)}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {line.track && mode !== "add" && (
                  <Field label="Batch" className="col-span-2" error={problems?.batch_id?.message}>
                    <BatchSelect
                      branchId={branch.id}
                      variantId={line.variant_id}
                      {...form.register(`lines.${index}.batch_id`)}
                    />
                  </Field>
                )}
                <Field
                  label={mode === "count" ? `Counted (${line.unit})` : `Quantity (${line.unit})`}
                  error={problems?.quantity?.message}
                >
                  <Input inputMode="decimal" {...form.register(`lines.${index}.quantity`)} />
                </Field>
                {mode === "add" && (
                  <Field
                    label={`Cost of 1 (${settings.currency})`}
                    error={problems?.unit_cost?.message}
                  >
                    <Input inputMode="decimal" {...form.register(`lines.${index}.unit_cost`)} />
                  </Field>
                )}
                {mode === "add" && line.track && (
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
      <Field
        label={mode === "count" ? "Note" : "Reason"}
        optional={mode === "count" || form.watch("kind") === "opening"}
        error={errors.reason?.message}
      >
        <Input {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
