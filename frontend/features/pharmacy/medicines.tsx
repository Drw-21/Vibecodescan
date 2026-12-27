"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { optionalText, requiredText } from "@/lib/validation";

type Row = OrgResult<"get", "/pharmacy/medicines">["items"][number];

export function Medicines() {
  const { can } = useOrganization();
  const { text, setText, search } = useSearch();
  const [missing, setMissing] = useState(false);
  const [editing, setEditing] = useState<Row | null>(null);
  const classes = useOrgGet("/pharmacy/classes");
  const list = useOrgList("/pharmacy/medicines", { query: { search, missing_only: missing } });
  const className = (id: string) => classes.data?.find((item) => item.id === id)?.name ?? "";
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-4 border-b border-line p-4">
        <SearchBox label="Search by brand or generic name" value={text} onText={setText} />
        <Checkbox
          label="Only without details"
          checked={missing}
          onChange={(event) => setMissing(event.target.checked)}
        />
      </div>
      <DataTable
        label="Medicines"
        rowKey={(row) => row.id}
        empty={search || missing ? "Nothing found" : "No products yet"}
        emptyHint="Add medicines under Products first. Then fill in their details here."
        {...list}
        columns={[
          {
            header: "Medicine",
            cell: (row) => (
              <>
                <p className="font-medium">{row.name}</p>
                <p className="text-muted">
                  {row.medicine &&
                    [row.medicine.generic_name, row.medicine.strength, row.medicine.dosage_form]
                      .filter(Boolean)
                      .join(", ")}
                </p>
              </>
            ),
          },
          {
            header: "Made by",
            secondary: true,
            cell: (row) => row.medicine?.manufacturer ?? row.brand ?? "–",
          },
          {
            header: "Selling rule",
            cell: (row) =>
              row.medicine ? (
                className(row.medicine.class_id)
              ) : (
                <Badge tone="warning">No details</Badge>
              ),
          },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              can("pharmacy.manage") && (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Edit ${row.name}`}
                  onClick={() => setEditing(row)}
                >
                  Edit
                </Button>
              ),
          },
        ]}
      />
      {editing && classes.data && (
        <MedicineDialog row={editing} classes={classes.data} onClose={() => setEditing(null)} />
      )}
    </Card>
  );
}

const schema = z.object({
  class_id: z.string().min(1, "Choose a rule"),
  generic_name: requiredText("Enter the generic name"),
  strength: optionalText(100),
  dosage_form: optionalText(100),
  manufacturer: optionalText(200),
  registration_number: optionalText(100),
});

function MedicineDialog({
  row,
  classes,
  onClose,
}: {
  row: Row;
  classes: OrgResult<"get", "/pharmacy/classes">;
  onClose: () => void;
}) {
  const save = useOrgWrite("put", "/pharmacy/medicines/{product_id}");
  const form = useZodForm(schema, {
    class_id: row.medicine?.class_id ?? "",
    generic_name: row.medicine?.generic_name ?? "",
    strength: row.medicine?.strength ?? "",
    dosage_form: row.medicine?.dosage_form ?? "",
    manufacturer: row.medicine?.manufacturer ?? "",
    registration_number: row.medicine?.registration_number ?? "",
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={row.name}
      form={form}
      success="Medicine saved"
      onClose={onClose}
      onSubmit={(body) => save.mutateAsync({ path: { product_id: row.id }, body })}
    >
      <Field
        label="Generic name"
        hint="People can then find it by this name at the till."
        error={errors.generic_name?.message}
      >
        <Input autoFocus {...form.register("generic_name")} />
      </Field>
      <Field
        label="Selling rule"
        hint="Follow your regulator's classification."
        error={errors.class_id?.message}
      >
        <Select {...form.register("class_id")}>
          <option value="">Choose</option>
          {classes.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </Select>
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Strength" optional error={errors.strength?.message}>
          <Input {...form.register("strength")} />
        </Field>
        <Field
          label="Form"
          optional
          hint="Such as tablet or syrup"
          error={errors.dosage_form?.message}
        >
          <Input {...form.register("dosage_form")} />
        </Field>
        <Field label="Manufacturer" optional error={errors.manufacturer?.message}>
          <Input {...form.register("manufacturer")} />
        </Field>
        <Field label="Registration number" optional error={errors.registration_number?.message}>
          <Input {...form.register("registration_number")} />
        </Field>
      </div>
    </FormDialog>
  );
}
