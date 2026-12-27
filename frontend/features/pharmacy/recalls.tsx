"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge, Notice } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { SearchPicker } from "@/components/ui/search-picker";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/dates";
import { formatNumber } from "@/lib/money";
import { optionalText } from "@/lib/validation";

type Batch = OrgResult<"get", "/pharmacy/batches">[number];

export function Recalls() {
  const { settings } = useOrganization();
  const recalls = useOrgGet("/pharmacy/recalls");
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader title="Recalls">
        <Button size="sm" variant="danger" onClick={() => setAdding(true)}>
          Recall a batch
        </Button>
      </CardHeader>
      <DataTable
        label="Recalls"
        rows={recalls.data}
        error={recalls.error}
        retry={() => void recalls.refetch()}
        rowKey={(row) => row.id}
        empty="No recalls"
        columns={[
          {
            header: "Recall",
            cell: (row) => (
              <>
                <Button variant="link" size="inline" onClick={() => setShown(row.id)}>
                  {row.number}
                </Button>
                <p className="text-muted">{row.reason}</p>
              </>
            ),
          },
          {
            header: "Batches",
            cell: (row) =>
              row.batches.map((batch) => (
                <p key={batch.id}>
                  {batch.label}, {batch.number}
                </p>
              )),
          },
          {
            header: "Started",
            secondary: true,
            cell: (row) => formatDateTime(row.created_at, settings.timezone),
          },
          {
            header: "Status",
            cell: (row) =>
              row.status === "open" ? <Badge tone="danger">Open</Badge> : <Badge>Closed</Badge>,
          },
        ]}
      />
      {adding && <RecallDialog onClose={() => setAdding(false)} onSaved={setShown} />}
      {shown && <RecallDetails recallId={shown} onClose={() => setShown(null)} />}
    </Card>
  );
}

const schema = z.object({
  reason: z.string().trim().min(3, "Say why").max(2000, "Use at most 2,000 characters"),
  reference: optionalText(200),
  batches: z.array(z.custom<Batch>()).min(1, "Choose at least one batch"),
});

function RecallDialog({
  onClose,
  onSaved,
}: {
  onClose: () => void;
  onSaved: (id: string) => void;
}) {
  const key = useOnceKey();
  const open = useOrgWrite("post", "/pharmacy/recalls");
  const form = useZodForm(schema, { reason: "", reference: "", batches: [] });
  const typed = useSearch();
  const found = useOrgGet(
    "/pharmacy/batches",
    { query: { search: typed.search } },
    { enabled: typed.search !== "" },
  );
  const { errors } = form.formState;
  const batches = form.watch("batches");
  const setBatches = (value: Batch[]) => form.setValue("batches", value, { shouldValidate: true });
  return (
    <FormDialog
      title="Recall a batch"
      description="It stops being sold at every branch as soon as you save."
      form={form}
      danger
      submitLabel="Stop selling"
      success="Batch blocked everywhere"
      onClose={onClose}
      onSubmit={async (values) => {
        const saved = await open.mutateAsync({
          key,
          body: {
            reason: values.reason,
            reference: values.reference,
            batch_ids: values.batches.map((batch) => batch.id),
          },
        });
        onSaved(saved.id);
      }}
    >
      <SearchPicker
        label="Find a batch by medicine or batch number"
        typed={typed}
        items={found.data}
        hint={(batch) => `${batch.number}, expires ${formatDate(batch.expiry_date)}`}
        onPick={(batch) => setBatches([...batches.filter((item) => item.id !== batch.id), batch])}
      />
      {errors.batches?.message && <p className="text-sm text-danger">{errors.batches.message}</p>}
      <ul className="space-y-1 text-sm">
        {batches.map((batch) => (
          <li key={batch.id} className="flex items-center justify-between">
            <span>
              <span className="font-medium">{batch.label}</span>, batch {batch.number}
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setBatches(batches.filter((item) => item.id !== batch.id))}
            >
              Remove<span className="sr-only"> batch {batch.number}</span>
            </Button>
          </li>
        ))}
      </ul>
      <Field label="Reason" error={errors.reason?.message}>
        <Textarea {...form.register("reason")} />
      </Field>
      <Field label="Notice number" optional error={errors.reference?.message}>
        <Input {...form.register("reference")} />
      </Field>
    </FormDialog>
  );
}

function RecallDetails({ recallId, onClose }: { recallId: string; onClose: () => void }) {
  const { settings } = useOrganization();
  const recall = useOrgGet("/pharmacy/recalls/{recall_id}", { path: { recall_id: recallId } });
  const [closing, setClosing] = useState(false);
  const data = recall.data;
  if (!data) return null;
  if (closing) return <CloseDialog recallId={recallId} onClose={() => setClosing(false)} />;
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(open) => !open && onClose()}
      title={`Recall ${data.number}`}
      description={[data.reason, data.reference].filter(Boolean).join(" · ")}
    >
      <div className="space-y-5">
        {data.outcome && <Notice title="Closed">{data.outcome}</Notice>}
        <section>
          <h3 className="font-semibold">Still in stock</h3>
          <p className="text-sm text-muted">
            Blocked from sale. Write it off under Stock, or return it under Purchasing.
          </p>
          <DataTable
            label="Still in stock"
            rows={data.in_stock}
            rowKey={(row) => `${row.branch_name}${row.label}${row.batch_number}`}
            empty="None left"
            columns={[
              { header: "Branch", cell: (row) => row.branch_name },
              { header: "Medicine", cell: (row) => row.label },
              { header: "Batch", cell: (row) => row.batch_number },
              {
                header: "Quantity",
                align: "right",
                cell: (row) => `${formatNumber(row.quantity)} ${row.unit}`,
              },
            ]}
          />
        </section>
        <section>
          <h3 className="font-semibold">Already sold</h3>
          <DataTable
            label="Already sold"
            rows={data.sold}
            rowKey={(row) => `${row.sale_number}${row.batch_number}${row.label}`}
            empty="None sold"
            columns={[
              {
                header: "Sale",
                cell: (row) => (
                  <>
                    <p>{row.sale_number}</p>
                    <p className="text-muted">
                      {formatDateTime(row.occurred_at, settings.timezone)}
                    </p>
                  </>
                ),
              },
              {
                header: "Customer",
                cell: (row) =>
                  row.customer_name
                    ? [row.customer_name, row.customer_phone].filter(Boolean).join(", ")
                    : "Not recorded",
              },
              { header: "Quantity", align: "right", cell: (row) => formatNumber(row.quantity) },
            ]}
          />
        </section>
        <section>
          <h3 className="font-semibold">Supplied by</h3>
          <DataTable
            label="Supplied by"
            rows={data.supplied}
            rowKey={(row) => `${row.receipt_number}${row.batch_number}${row.label}`}
            empty="No delivery recorded for these batches"
            columns={[
              { header: "Supplier", cell: (row) => row.supplier_name },
              { header: "Delivery", cell: (row) => row.receipt_number },
              { header: "Quantity", align: "right", cell: (row) => formatNumber(row.quantity) },
            ]}
          />
        </section>
        {data.status === "open" && (
          <div className="text-right">
            <Button variant="secondary" onClick={() => setClosing(true)}>
              Close recall
            </Button>
          </div>
        )}
      </div>
    </Dialog>
  );
}

const closeSchema = z.object({
  outcome: z.string().trim().min(3, "Say what was done").max(2000, "Use at most 2,000 characters"),
  release: z.boolean(),
});

function CloseDialog({ recallId, onClose }: { recallId: string; onClose: () => void }) {
  const close = useOrgWrite("post", "/pharmacy/recalls/{recall_id}/close");
  const form = useZodForm(closeSchema, { outcome: "", release: false });
  return (
    <FormDialog
      title="Close this recall?"
      form={form}
      submitLabel="Close recall"
      success="Recall closed"
      onClose={onClose}
      onSubmit={(body) => close.mutateAsync({ path: { recall_id: recallId }, body })}
    >
      <Field label="What was done?" error={form.formState.errors.outcome?.message}>
        <Textarea autoFocus {...form.register("outcome")} />
      </Field>
      <Checkbox
        label="The recall was a mistake, so put the batches back on sale"
        {...form.register("release")}
      />
    </FormDialog>
  );
}
