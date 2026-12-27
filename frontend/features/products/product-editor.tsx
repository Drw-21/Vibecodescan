"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, ErrorState, Loading, Notice } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { fixed, formatNumber, toText } from "@/lib/money";
import { amount, optionalText, positiveAmount, requiredText } from "@/lib/validation";

type Product = OrgResult<"get", "/products/{product_id}">;
type Variant = Product["variants"][number];
type Pack = Variant["packs"][number];

/** Each part saves on its own, so changing one price never touches anything else. */
export function ProductEditor({ productId, onClose }: { productId: string; onClose: () => void }) {
  const product = useOrgGet("/products/{product_id}", { path: { product_id: productId } });
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(open) => !open && onClose()}
      title={product.data?.name ?? "Product"}
    >
      {product.error && !product.data && <ErrorState error={product.error} />}
      {!product.data && !product.error && <Loading />}
      {product.data && (
        <div className="space-y-6">
          <DetailsForm product={product.data} />
          {product.data.variants.map((variant) => (
            <section key={variant.id} className="space-y-3 border-t border-line pt-5">
              <h3 className="font-semibold">
                {variant.name ?? "Prices"} <span className="text-muted">per {variant.unit}</span>
              </h3>
              {variant.packs.map((pack) => (
                <PackForm key={pack.id} pack={pack} unit={variant.unit} />
              ))}
              <NewPack variant={variant} />
              {product.data.kind === "goods" && <ReorderForm variant={variant} />}
            </section>
          ))}
        </div>
      )}
    </Dialog>
  );
}

const detailsSchema = z.object({
  name: requiredText("Enter the product name"),
  brand: optionalText(100),
  category_id: z.string().transform((value) => value || null),
  tax_code_id: z.string(),
  track_batches: z.boolean(),
  is_active: z.boolean(),
});

function DetailsForm({ product }: { product: Product }) {
  const notify = useToast();
  const categories = useOrgGet("/categories");
  const taxCodes = useOrgGet("/tax-codes");
  const update = useOrgWrite("patch", "/products/{product_id}");
  const form = useZodForm(detailsSchema, {
    name: product.name,
    brand: product.brand ?? "",
    category_id: product.category_id ?? "",
    tax_code_id: product.tax_code_id,
    track_batches: product.track_batches,
    is_active: product.is_active,
  });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (body) => {
    try {
      await update.mutateAsync({ path: { product_id: product.id }, body });
      notify("Product saved");
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  // The choices must exist before the form can show the current one.
  if (!categories.data || !taxCodes.data) return <Loading />;
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Product name" error={errors.name?.message}>
          <Input {...form.register("name")} />
        </Field>
        <Field label="Brand or maker" optional error={errors.brand?.message}>
          <Input {...form.register("brand")} />
        </Field>
        <Field label="Category" optional>
          <Select {...form.register("category_id")}>
            <option value="">None</option>
            {categories.data.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Tax">
          <Select {...form.register("tax_code_id")}>
            {taxCodes.data.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {product.kind === "goods" && (
        <Checkbox label="Track batches and expiry dates" {...form.register("track_batches")} />
      )}
      <Checkbox label="On sale" {...form.register("is_active")} />
      <Button type="submit" size="sm" busy={isSubmitting}>
        Save details
      </Button>
    </form>
  );
}

const packSchema = z.object({ price: amount, barcode: optionalText(60), is_active: z.boolean() });

function PackForm({ pack, unit }: { pack: Pack; unit: string }) {
  const { settings } = useOrganization();
  const notify = useToast();
  const update = useOrgWrite("patch", "/packs/{pack_id}");
  const form = useZodForm(packSchema, {
    price: toText(fixed(pack.price)),
    barcode: pack.barcode ?? "",
    is_active: pack.is_active,
  });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (body) => {
    try {
      await update.mutateAsync({ path: { pack_id: pack.id }, body });
      notify(`${pack.name} saved`);
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form
      onSubmit={submit}
      noValidate
      aria-label={pack.name}
      className="grid grid-cols-2 items-end gap-3 rounded-control bg-canvas p-3 sm:grid-cols-[1fr_1fr_1fr_auto_auto]"
    >
      <p className="self-center text-sm">
        <span className="font-medium">{pack.name}</span>
        <br />
        <span className="text-muted">
          {formatNumber(pack.units)} {unit}
        </span>
      </p>
      <Field
        label={`Price (${settings.currency})`}
        error={errors.price?.message ?? errors.root?.message}
      >
        <Input inputMode="decimal" {...form.register("price")} />
      </Field>
      <Field label="Barcode" error={errors.barcode?.message}>
        <Input {...form.register("barcode")} />
      </Field>
      <Checkbox label="On sale" className="pb-2.5" {...form.register("is_active")} />
      <Button type="submit" variant="secondary" busy={isSubmitting}>
        Save<span className="sr-only"> {pack.name}</span>
      </Button>
    </form>
  );
}

const newPackSchema = z.object({
  name: requiredText("Enter a name", 50),
  units: positiveAmount,
  price: amount,
  barcode: optionalText(60),
});

function NewPack({ variant }: { variant: Variant }) {
  const [open, setOpen] = useState(false);
  const notify = useToast();
  const create = useOrgWrite("post", "/variants/{variant_id}/packs");
  const form = useZodForm(newPackSchema, { name: "", units: "", price: "", barcode: "" });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (body) => {
    try {
      await create.mutateAsync({ path: { variant_id: variant.id }, body });
      notify("Pack added");
      form.reset();
      setOpen(false);
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  if (!open) {
    return (
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
        Add another pack
      </Button>
    );
  }
  return (
    <form onSubmit={submit} noValidate className="grid grid-cols-2 items-end gap-3 sm:grid-cols-5">
      <Field label="Pack name" error={errors.name?.message ?? errors.root?.message}>
        <Input {...form.register("name")} />
      </Field>
      <Field label={`Holds (${variant.unit})`} error={errors.units?.message}>
        <Input inputMode="decimal" {...form.register("units")} />
      </Field>
      <Field label="Pack price" error={errors.price?.message}>
        <Input inputMode="decimal" {...form.register("price")} />
      </Field>
      <Field label="Barcode" error={errors.barcode?.message}>
        <Input {...form.register("barcode")} />
      </Field>
      <Button type="submit" busy={isSubmitting}>
        Add pack
      </Button>
    </form>
  );
}

const reorderSchema = z.object({ reorder_level: amount, reorder_quantity: amount });

function ReorderForm({ variant }: { variant: Variant }) {
  const notify = useToast();
  const update = useOrgWrite("patch", "/variants/{variant_id}");
  const form = useZodForm(reorderSchema, {
    reorder_level: toText(fixed(variant.reorder_level)),
    reorder_quantity: toText(fixed(variant.reorder_quantity)),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (body) => {
    try {
      await update.mutateAsync({ path: { variant_id: variant.id }, body });
      notify("Stock warning saved");
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate className="flex flex-wrap items-end gap-3">
      {!variant.is_active && <Badge>Removed</Badge>}
      <Field
        label="Warn me when stock falls to"
        error={errors.reorder_level?.message ?? errors.root?.message}
      >
        <Input inputMode="decimal" {...form.register("reorder_level")} />
      </Field>
      <Field label="Usual amount to reorder" error={errors.reorder_quantity?.message}>
        <Input inputMode="decimal" {...form.register("reorder_quantity")} />
      </Field>
      <Button type="submit" variant="secondary" busy={isSubmitting}>
        Save warning
      </Button>
    </form>
  );
}
