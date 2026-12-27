"use client";

import { Plus, Trash2 } from "lucide-react";
import { useFieldArray } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import { amount, optionalText, positiveAmount, requiredText } from "@/lib/validation";

const schema = z.object({
  name: requiredText("Enter the product name"),
  variant: optionalText(100),
  brand: optionalText(100),
  category_id: z.string(),
  tax_code_id: z.string(),
  kind: z.enum(["goods", "service"]),
  sku: optionalText(60),
  unit: requiredText("Enter the unit", 30),
  price: amount,
  barcode: optionalText(60),
  reorder_level: amount,
  reorder_quantity: amount,
  track_batches: z.boolean(),
  packs: z.array(
    z.object({
      name: requiredText("Enter a name", 50),
      units: positiveAmount,
      price: amount,
      barcode: optionalText(60),
    }),
  ),
});

export function ProductDialog({ onClose }: { onClose: () => void }) {
  const { settings } = useOrganization();
  const key = useOnceKey();
  const categories = useOrgGet("/categories");
  const taxCodes = useOrgGet("/tax-codes");
  const create = useOrgWrite("post", "/products");
  const form = useZodForm(schema, {
    name: "",
    variant: "",
    brand: "",
    category_id: "",
    tax_code_id: "",
    kind: "goods",
    sku: "",
    unit: settings.pharmacy_enabled ? "tablet" : "piece",
    price: "",
    barcode: "",
    reorder_level: "0",
    reorder_quantity: "0",
    track_batches: settings.pharmacy_enabled,
    packs: [],
  });
  const packs = useFieldArray({ control: form.control, name: "packs" });
  const { errors } = form.formState;
  const unit = form.watch("unit") || "unit";
  const isGoods = form.watch("kind") === "goods";
  return (
    <FormDialog
      title="Add product"
      size="lg"
      form={form}
      success="Product added"
      onClose={onClose}
      onSubmit={(values) =>
        create.mutateAsync({
          key,
          body: {
            name: values.name,
            brand: values.brand,
            kind: values.kind,
            category_id: values.category_id || null,
            tax_code_id: values.tax_code_id || null,
            track_batches: isGoods && values.track_batches,
            variants: [
              {
                name: values.variant,
                sku: values.sku,
                unit: values.unit,
                reorder_level: values.reorder_level,
                reorder_quantity: values.reorder_quantity,
                packs: [
                  { name: values.unit, units: "1", price: values.price, barcode: values.barcode },
                  ...values.packs,
                ],
              },
            ],
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Product name" error={errors.name?.message}>
          <Input {...form.register("name")} />
        </Field>
        <Field
          label="Size, strength or colour"
          optional
          hint="For example, 500mg."
          error={errors.variant?.message}
        >
          <Input {...form.register("variant")} />
        </Field>
        <Field label="Brand or maker" optional error={errors.brand?.message}>
          <Input {...form.register("brand")} />
        </Field>
        <Field label="Type">
          <Select {...form.register("kind")}>
            <option value="goods">Goods kept in stock</option>
            <option value="service">Service</option>
          </Select>
        </Field>
        <Field label="Category" optional>
          <Select {...form.register("category_id")}>
            <option value="">None</option>
            {categories.data?.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Tax">
          <Select {...form.register("tax_code_id")}>
            <option value="">Usual tax</option>
            {taxCodes.data
              ?.filter((item) => item.is_active)
              .map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
          </Select>
        </Field>
        <Field
          label="Smallest unit you sell"
          hint="For example, tablet, bottle or kg. Stock is counted in this."
          error={errors.unit?.message}
        >
          <Input {...form.register("unit")} />
        </Field>
        <Field label={`Price of 1 ${unit} (${settings.currency})`} error={errors.price?.message}>
          <Input inputMode="decimal" {...form.register("price")} />
        </Field>
        <Field label="Barcode" optional error={errors.barcode?.message}>
          <Input {...form.register("barcode")} />
        </Field>
        <Field label="Product code (SKU)" optional error={errors.sku?.message}>
          <Input {...form.register("sku")} />
        </Field>
        {isGoods && (
          <>
            <Field
              label="Warn me when stock falls to"
              hint="0 means no warning."
              error={errors.reorder_level?.message}
            >
              <Input inputMode="decimal" {...form.register("reorder_level")} />
            </Field>
            <Field label="Usual amount to reorder" error={errors.reorder_quantity?.message}>
              <Input inputMode="decimal" {...form.register("reorder_quantity")} />
            </Field>
          </>
        )}
      </div>
      {isGoods && (
        <Checkbox
          label="Track batches and expiry dates"
          hint="Needed for medicines and food. The earliest to expire is sold first."
          {...form.register("track_batches")}
        />
      )}
      <fieldset className="space-y-3">
        <legend className="text-sm font-medium">Also sold in larger packs</legend>
        {packs.fields.map((field, index) => (
          <div
            key={field.id}
            className="grid grid-cols-2 gap-3 sm:grid-cols-[1fr_1fr_1fr_1fr_auto]"
          >
            <Field label="Pack name" error={errors.packs?.[index]?.name?.message}>
              <Input placeholder="Strip" {...form.register(`packs.${index}.name`)} />
            </Field>
            <Field label={`Holds (${unit})`} error={errors.packs?.[index]?.units?.message}>
              <Input inputMode="decimal" {...form.register(`packs.${index}.units`)} />
            </Field>
            <Field label="Pack price" error={errors.packs?.[index]?.price?.message}>
              <Input inputMode="decimal" {...form.register(`packs.${index}.price`)} />
            </Field>
            <Field label="Pack barcode" error={errors.packs?.[index]?.barcode?.message}>
              <Input {...form.register(`packs.${index}.barcode`)} />
            </Field>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Remove pack"
              className="self-end"
              onClick={() => packs.remove(index)}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </div>
        ))}
        <Button
          variant="secondary"
          size="sm"
          onClick={() => packs.append({ name: "", units: "", price: "", barcode: "" })}
        >
          <Plus className="size-4" aria-hidden /> Add pack
        </Button>
      </fieldset>
    </FormDialog>
  );
}
