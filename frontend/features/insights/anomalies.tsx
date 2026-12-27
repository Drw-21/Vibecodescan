"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge, Notice } from "@/components/ui/feedback";
import { controlClass, Field, Select, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/dates";
import { formatMoney, formatNumber, formatPercent } from "@/lib/money";

type Row = OrgResult<"get", "/insights/anomalies">["items"][number];

export function Anomalies({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const [status, setStatus] = useState<"open" | "reviewed">("open");
  const [shown, setShown] = useState<Row | null>(null);
  const list = useOrgList("/insights/anomalies", { query: { branch_id: branchId, status } });
  const show = (row: Row, value: string) =>
    row.measure === "money"
      ? formatMoney(value, settings.currency)
      : row.measure === "share"
        ? formatPercent(value)
        : formatNumber(value);
  return (
    <div className="space-y-5">
      <Notice>
        Figures far outside their usual range, checked every night. Unusual does not mean wrong:
        look at the records, then say what it was.
      </Notice>
      <Card>
        <CardHeader title="Unusual figures">
          <select
            aria-label="Reviewed or not"
            className={cn(controlClass, "w-auto")}
            value={status}
            onChange={(event) => setStatus(event.target.value as typeof status)}
          >
            <option value="open">To look at</option>
            <option value="reviewed">Reviewed</option>
          </select>
        </CardHeader>
        <DataTable
          label="Unusual figures"
          rowKey={(row) => row.id}
          empty={status === "open" ? "Nothing unusual to look at" : "Nothing reviewed yet"}
          {...list}
          columns={[
            {
              header: "What",
              cell: (row) => (
                <>
                  <p className="font-medium">{row.title}</p>
                  <p className="text-muted">{formatDate(row.happened_on)}</p>
                </>
              ),
            },
            { header: "Figure", align: "right", cell: (row) => show(row, row.value) },
            {
              header: "Usually",
              align: "right",
              secondary: true,
              cell: (row) => `${show(row, row.usual_low)} – ${show(row, row.usual_high)}`,
            },
            {
              header: "Actions",
              align: "right",
              cell: (row) =>
                row.status === "open" ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Look at ${row.title}`}
                    onClick={() => setShown(row)}
                  >
                    Look
                  </Button>
                ) : (
                  <>
                    <Badge tone={row.status === "problem" ? "danger" : "good"}>
                      {row.status === "problem" ? "A problem" : "Explained"}
                    </Badge>
                    <p className="text-muted">{row.note}</p>
                  </>
                ),
            },
          ]}
        />
      </Card>
      {shown && <Review row={shown} show={show} onClose={() => setShown(null)} />}
    </div>
  );
}

const schema = z.object({
  status: z.enum(["explained", "problem"]),
  note: z.string().trim().min(3, "Say what it was").max(2000, "Use at most 2,000 characters"),
});

function Review({
  row,
  show,
  onClose,
}: {
  row: Row;
  show: (row: Row, value: string) => string;
  onClose: () => void;
}) {
  const save = useOrgWrite("post", "/insights/anomalies/{anomaly_id}/review");
  const form = useZodForm(schema, { status: "explained", note: "" });
  const records = row.records as unknown as { id: string; label: string; amount: string }[];
  return (
    <FormDialog
      title={row.title}
      description={`${formatDate(row.happened_on)}: ${show(row, row.value)}. Usually about ${show(row, row.usual)}.`}
      form={form}
      submitLabel="Save review"
      success="Review saved"
      onClose={onClose}
      onSubmit={(body) => save.mutateAsync({ path: { anomaly_id: row.id }, body })}
    >
      {records.length > 0 && (
        <div className="max-h-60 overflow-y-auto">
          <DataTable
            label="Records to look at"
            rows={records}
            rowKey={(record) => `${record.id}${record.label}`}
            empty="No records"
            columns={[
              { header: "Record", cell: (record) => record.label },
              { header: "Amount", align: "right", cell: (record) => show(row, record.amount) },
            ]}
          />
        </div>
      )}
      <Field label="What was it?" error={form.formState.errors.status?.message}>
        <Select {...form.register("status")}>
          <option value="explained">There is a good explanation</option>
          <option value="problem">It is a problem</option>
        </Select>
      </Field>
      <Field label="Explanation" error={form.formState.errors.note?.message}>
        <Textarea {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}
