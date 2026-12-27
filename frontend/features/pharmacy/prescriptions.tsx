"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useFieldArray } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { ItemPicker } from "@/features/stock/item-picker";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { formatNumber } from "@/lib/money";
import { optionalDate, optionalText, positiveAmount, requiredText } from "@/lib/validation";

type Prescription = OrgResult<"get", "/pharmacy/prescriptions">["items"][number];
const STATUS: Record<string, React.ReactNode> = {
  open: <Badge tone="info">Open</Badge>,
  completed: <Badge tone="good">All given</Badge>,
  cancelled: <Badge>Cancelled</Badge>,
};

export function Prescriptions() {
  const { branch } = useOrganization();
  const { text, setText, search } = useSearch();
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<Prescription | null>(null);
  const [cancelling, setCancelling] = useState<Prescription | null>(null);
  const list = useOrgList("/pharmacy/prescriptions", {
    query: { branch_id: branch.id, search },
  });
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-4">
        <SearchBox label="Search by patient or number" value={text} onText={setText} />
        <Button size="sm" onClick={() => setAdding(true)}>
          Record prescription
        </Button>
      </div>
      <DataTable
        label="Prescriptions"
        rowKey={(row) => row.id}
        empty={search ? "Nothing found" : "No prescriptions yet"}
        {...list}
        columns={[
          {
            header: "Number",
            cell: (row) => (
              <Button variant="link" size="inline" onClick={() => setShown(row)}>
                {row.number}
              </Button>
            ),
          },
          { header: "Patient", cell: (row) => row.patient_name },
          { header: "Prescriber", secondary: true, cell: (row) => row.prescriber_name },
          { header: "Written", secondary: true, cell: (row) => formatDate(row.issued_on) },
          { header: "Status", cell: (row) => STATUS[row.status] },
        ]}
      />
      {adding && <PrescriptionDialog onClose={() => setAdding(false)} />}
      {shown && (
        <Dialog
          open
          size="lg"
          onOpenChange={(open) => !open && setShown(null)}
          title={`${shown.number}, ${shown.patient_name}`}
          description={`Written by ${shown.prescriber_name} on ${formatDate(shown.issued_on)}${
            shown.valid_until ? `, valid until ${formatDate(shown.valid_until)}` : ""
          }`}
        >
          <div className="mb-3">{STATUS[shown.status]}</div>
          <DataTable
            label="Prescribed medicines"
            rows={shown.lines}
            rowKey={(row) => row.id}
            empty="No medicines"
            columns={[
              {
                header: "Medicine",
                cell: (row) => (
                  <>
                    <p className="font-medium">{row.label}</p>
                    <p className="text-muted">{row.directions}</p>
                  </>
                ),
              },
              {
                header: "Prescribed",
                align: "right",
                cell: (row) => `${formatNumber(row.quantity)} ${row.unit}`,
              },
              { header: "Given", align: "right", cell: (row) => formatNumber(row.dispensed) },
            ]}
          />
          {shown.note && <p className="mt-3 text-sm">{shown.note}</p>}
          {shown.status === "open" && (
            <div className="mt-4 text-right">
              <Button
                variant="secondary"
                onClick={() => {
                  setCancelling(shown);
                  setShown(null);
                }}
              >
                Cancel prescription
              </Button>
            </div>
          )}
        </Dialog>
      )}
      {cancelling && <CancelDialog prescription={cancelling} onClose={() => setCancelling(null)} />}
    </Card>
  );
}

const schema = z.object({
  patient_name: requiredText("Enter the patient's name"),
  patient_phone: optionalText(50),
  prescriber_name: requiredText("Enter the prescriber's name"),
  prescriber_registration: optionalText(100),
  issued_on: z.string().min(1, "Enter the date"),
  valid_until: optionalDate,
  note: optionalText(1000),
  lines: z
    .array(
      z.object({
        variant_id: z.string(),
        label: z.string(),
        unit: z.string(),
        quantity: positiveAmount,
        directions: optionalText(500),
      }),
    )
    .min(1, "Add at least one medicine"),
});

function PrescriptionDialog({ onClose }: { onClose: () => void }) {
  const { branch, settings } = useOrganization();
  const key = useOnceKey();
  const create = useOrgWrite("post", "/pharmacy/prescriptions");
  const form = useZodForm(schema, {
    patient_name: "",
    patient_phone: "",
    prescriber_name: "",
    prescriber_registration: "",
    issued_on: today(settings.timezone),
    valid_until: "",
    note: "",
    lines: [],
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Record prescription"
      description="Copy it exactly as the prescriber wrote it."
      size="lg"
      form={form}
      success="Prescription recorded"
      onClose={onClose}
      onSubmit={({ lines: rows, ...rest }) =>
        create.mutateAsync({
          key,
          body: {
            ...rest,
            branch_id: branch.id,
            lines: rows.map(({ variant_id, quantity, directions }) => ({
              variant_id,
              quantity,
              directions,
            })),
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Patient's name" error={errors.patient_name?.message}>
          <Input autoFocus {...form.register("patient_name")} />
        </Field>
        <Field label="Patient's phone" optional error={errors.patient_phone?.message}>
          <Input type="tel" {...form.register("patient_phone")} />
        </Field>
        <Field label="Prescriber's name" error={errors.prescriber_name?.message}>
          <Input {...form.register("prescriber_name")} />
        </Field>
        <Field
          label="Prescriber's registration number"
          optional
          error={errors.prescriber_registration?.message}
        >
          <Input {...form.register("prescriber_registration")} />
        </Field>
        <Field label="Date written" error={errors.issued_on?.message}>
          <Input type="date" max={today(settings.timezone)} {...form.register("issued_on")} />
        </Field>
        <Field label="Valid until" optional error={errors.valid_until?.message}>
          <Input type="date" {...form.register("valid_until")} />
        </Field>
      </div>
      <ItemPicker
        branchId={branch.id}
        onPick={(item) => {
          if (form.getValues("lines").some((line) => line.variant_id === item.id)) return;
          lines.append({
            variant_id: item.id,
            label: item.label,
            unit: item.unit,
            quantity: "",
            directions: "",
          });
        }}
      />
      {errors.lines?.message && <p className="text-sm text-danger">{errors.lines.message}</p>}
      <ul className="space-y-3">
        {lines.fields.map((line, index) => (
          <li
            key={line.id}
            className="grid grid-cols-[1fr_auto] items-end gap-3 rounded-control bg-canvas p-3 sm:grid-cols-[8rem_1fr_auto]"
          >
            <p className="col-span-full text-sm font-medium">{line.label}</p>
            <Field
              label={`Quantity (${line.unit})`}
              error={errors.lines?.[index]?.quantity?.message}
            >
              <Input inputMode="decimal" {...form.register(`lines.${index}.quantity`)} />
            </Field>
            <Field
              label="Directions, as written"
              optional
              error={errors.lines?.[index]?.directions?.message}
            >
              <Input {...form.register(`lines.${index}.directions`)} />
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
        <Textarea {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}

const cancelSchema = z.object({
  reason: z.string().trim().min(3, "Give a reason").max(500, "Use at most 500 characters"),
});

function CancelDialog({
  prescription,
  onClose,
}: {
  prescription: Prescription;
  onClose: () => void;
}) {
  const cancel = useOrgWrite("post", "/pharmacy/prescriptions/{prescription_id}/cancel");
  const form = useZodForm(cancelSchema, { reason: "" });
  return (
    <FormDialog
      title={`Cancel ${prescription.number}?`}
      description="Nothing more can be sold on this prescription."
      form={form}
      danger
      submitLabel="Cancel prescription"
      success="Prescription cancelled"
      onClose={onClose}
      onSubmit={(body) => cancel.mutateAsync({ path: { prescription_id: prescription.id }, body })}
    >
      <Field label="Reason" error={form.formState.errors.reason?.message}>
        <Input autoFocus {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
