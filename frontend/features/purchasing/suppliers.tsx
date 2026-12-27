"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney, formatNumber } from "@/lib/money";
import { optionalText, requiredText } from "@/lib/validation";
import { PayDialog } from "./pay-dialog";

type Supplier = OrgResult<"get", "/suppliers/{supplier_id}">;

export function Suppliers() {
  const { can, settings } = useOrganization();
  const { text, setText, search } = useSearch();
  const list = useOrgList("/suppliers", { query: { search } });
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader title="Suppliers">
        <SearchBox label="Search suppliers" value={text} onText={setText} />
        {can("purchasing.manage") && (
          <Button size="sm" onClick={() => setAdding(true)}>
            Add supplier
          </Button>
        )}
      </CardHeader>
      <DataTable
        label="Suppliers"
        rowKey={(row) => row.id}
        empty={search ? "No supplier found" : "No suppliers yet"}
        {...list}
        columns={[
          {
            header: "Name",
            cell: (row) => (
              <>
                <Button variant="link" size="inline" onClick={() => setShown(row.id)}>
                  {row.name}
                </Button>{" "}
                {!row.is_active && <Badge>Inactive</Badge>}
              </>
            ),
          },
          { header: "Phone", secondary: true, cell: (row) => row.phone ?? "–" },
          { header: "Delivers in", secondary: true, cell: leadTime },
          {
            header: "You owe",
            align: "right",
            cell: (row) => formatMoney(row.balance, settings.currency),
          },
        ]}
      />
      {adding && <SupplierDialog onClose={() => setAdding(false)} />}
      {shown && <SupplierDetails supplierId={shown} onClose={() => setShown(null)} />}
    </Card>
  );
}

function leadTime(supplier: Supplier): string {
  if (supplier.measured_lead_days !== null) {
    const orders = `${supplier.measured_orders} ${supplier.measured_orders === 1 ? "order" : "orders"}`;
    return `${formatNumber(supplier.measured_lead_days)} days (from ${orders})`;
  }
  return supplier.lead_days === null ? "–" : `${supplier.lead_days} days (as entered)`;
}

function SupplierDetails({ supplierId, onClose }: { supplierId: string; onClose: () => void }) {
  const { can, settings } = useOrganization();
  const path = { supplier_id: supplierId };
  const supplier = useOrgGet("/suppliers/{supplier_id}", { path }).data;
  const [open, setOpen] = useState<"edit" | "pay" | null>(null);
  if (!supplier) return null;
  if (open === "edit") return <SupplierDialog supplier={supplier} onClose={() => setOpen(null)} />;
  if (open === "pay") {
    const owed = fixed(supplier.balance) > 0n ? supplier.balance : "0";
    return <PayDialog supplier={supplier} amount={owed} onClose={() => setOpen(null)} />;
  }
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={supplier.name}
      description={[supplier.contact_name, supplier.phone, supplier.email]
        .filter(Boolean)
        .join(" · ")}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p>
          You owe{" "}
          <span className="font-semibold">{formatMoney(supplier.balance, settings.currency)}</span>
          <span className="text-muted">. Pay within {supplier.payment_days} days.</span>
        </p>
        <div className="flex gap-2">
          {can("purchasing.manage") && (
            <Button size="sm" variant="secondary" onClick={() => setOpen("edit")}>
              Edit
            </Button>
          )}
          {can("purchasing.pay") && (
            <Button size="sm" onClick={() => setOpen("pay")}>
              Pay
            </Button>
          )}
        </div>
      </div>
      {supplier.note && <p className="mb-4 text-sm">{supplier.note}</p>}
      {can("costs.view") && <Statement supplierId={supplierId} />}
    </Dialog>
  );
}

function Statement({ supplierId }: { supplierId: string }) {
  const { settings } = useOrganization();
  const list = useOrgList("/suppliers/{supplier_id}/statement", {
    path: { supplier_id: supplierId },
  });
  return (
    <DataTable
      label="Account history"
      rowKey={(row) => row.id}
      empty="No invoices or payments yet"
      {...list}
      columns={[
        { header: "When", cell: (row) => formatDateTime(row.occurred_at, settings.timezone) },
        { header: "What", cell: (row) => row.description },
        { header: "Reference", secondary: true, cell: (row) => row.reference ?? "–" },
        {
          header: "Amount",
          align: "right",
          cell: (row) => formatMoney(row.amount, settings.currency),
        },
      ]}
    />
  );
}

const days = z
  .string()
  .trim()
  .refine((value) => value === "" || (/^\d+$/.test(value) && Number(value) <= 365), {
    message: "Enter days, up to 365",
  });
const schema = z.object({
  name: requiredText("Enter a name"),
  contact_name: optionalText(200),
  phone: optionalText(50),
  email: z
    .union([z.literal(""), z.email("Enter a valid email address")])
    .transform((value) => value || null),
  tax_number: optionalText(50),
  address: optionalText(500),
  note: optionalText(1000),
  payment_days: days.transform((value) => Number(value || 0)),
  lead_days: days.transform((value) => (value === "" ? null : Number(value))),
  is_active: z.boolean(),
});

function SupplierDialog({ supplier, onClose }: { supplier?: Supplier; onClose: () => void }) {
  const create = useOrgWrite("post", "/suppliers");
  const update = useOrgWrite("patch", "/suppliers/{supplier_id}");
  const form = useZodForm(schema, {
    name: supplier?.name ?? "",
    contact_name: supplier?.contact_name ?? "",
    phone: supplier?.phone ?? "",
    email: supplier?.email ?? "",
    tax_number: supplier?.tax_number ?? "",
    address: supplier?.address ?? "",
    note: supplier?.note ?? "",
    payment_days: String(supplier?.payment_days ?? 0),
    lead_days: supplier?.lead_days?.toString() ?? "",
    is_active: supplier?.is_active ?? true,
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={supplier ? "Edit supplier" : "New supplier"}
      form={form}
      success="Supplier saved"
      onClose={onClose}
      onSubmit={({ is_active, ...body }) =>
        supplier
          ? update.mutateAsync({
              path: { supplier_id: supplier.id },
              body: { ...body, is_active },
            })
          : create.mutateAsync({ body })
      }
    >
      <Field label="Name" error={errors.name?.message}>
        <Input autoFocus {...form.register("name")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Contact person" optional error={errors.contact_name?.message}>
          <Input {...form.register("contact_name")} />
        </Field>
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
          label="Days to pay an invoice"
          hint="0 means pay on delivery"
          error={errors.payment_days?.message}
        >
          <Input inputMode="numeric" {...form.register("payment_days")} />
        </Field>
        <Field
          label="Days to deliver"
          optional
          hint="Used until real deliveries are measured"
          error={errors.lead_days?.message}
        >
          <Input inputMode="numeric" {...form.register("lead_days")} />
        </Field>
      </div>
      <Field label="Address" optional error={errors.address?.message}>
        <Input {...form.register("address")} />
      </Field>
      <Field label="Note" optional error={errors.note?.message}>
        <Textarea {...form.register("note")} />
      </Field>
      {supplier && <Checkbox label="Active" {...form.register("is_active")} />}
    </FormDialog>
  );
}
