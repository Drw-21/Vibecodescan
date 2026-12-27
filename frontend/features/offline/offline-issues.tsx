"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { controlClass, Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { SaleDialog } from "@/features/sales/sale-dialog";
import { BatchSelect } from "@/features/stock/batch-select";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/dates";
import { formatMoney, formatNumber, formatPercent } from "@/lib/money";

type Issue = OrgResult<"get", "/sync/issues">["items"][number];

/** What was unusual about the sale, in one sentence. */
function explain(issue: Issue, currency: string): string {
  const facts = issue.details as Record<string, string>;
  switch (issue.kind) {
    case "stock":
      return `${formatNumber(facts.short ?? "0")} ${facts.unit} of ${facts.item} more were sold than were recorded in stock.`;
    case "price":
      return `${facts.item} was sold at ${formatMoney(facts.charged, currency)}. The price was ${formatMoney(facts.price, currency)}.`;
    case "tax":
      return `${facts.item} was sold with ${formatPercent(facts.used)} tax or an old tax setting. The rate is ${formatPercent(facts.rate)}.`;
    case "discount":
      return `A discount of ${formatMoney(facts.discount, currency)} was given without approval.`;
    case "restricted": {
      const missing = (issue.details.missing as string[]).join(" and ");
      return `${facts.item} was sold without a ${missing}.`;
    }
    case "changed":
      return `Before the connection broke this sale was saved with a total of ${formatMoney(facts.saved, currency)}. The receipt ${facts.printed} the customer got says something else (${formatMoney(facts.paid, currency)} was paid). Check it and correct the sale if needed.`;
    case "late":
      return `It arrived later than the ${facts.limit_hours} hours a till may sell offline.`;
    case "closed_till":
      return "It arrived after its till was closed. The cash count of that till was corrected.";
    case "clock":
      return "The clock of the till was wrong, so the time of the sale was corrected.";
    default:
      return issue.kind;
  }
}

export function OfflineIssues() {
  const { branch, settings } = useOrganization();
  const [status, setStatus] = useState<"open" | "settled">("open");
  const [chosen, setChosen] = useState<Issue | null>(null);
  const [sale, setSale] = useState<string | null>(null);
  const list = useOrgList("/sync/issues", { query: { branch_id: branch.id, status } });
  return (
    <Card>
      <CardHeader title="Offline sales to check">
        <select
          aria-label="Settled or not"
          className={cn(controlClass, "w-auto")}
          value={status}
          onChange={(event) => setStatus(event.target.value as typeof status)}
        >
          <option value="open">To check</option>
          <option value="settled">Settled</option>
        </select>
      </CardHeader>
      <DataTable
        label="Offline sales to check"
        rowKey={(row) => row.id}
        empty={status === "open" ? "Nothing to check" : "Nothing settled yet"}
        {...list}
        columns={[
          {
            header: "Receipt",
            cell: (row) => (
              <>
                <Button variant="link" size="inline" onClick={() => setSale(row.sale_id)}>
                  {row.sale_number}
                </Button>
                <p className="text-muted">{formatDateTime(row.sold_at, settings.timezone)}</p>
              </>
            ),
          },
          { header: "What to check", cell: (row) => explain(row, settings.currency) },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              row.status === "open" ? (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Settle ${row.sale_number}`}
                  onClick={() => setChosen(row)}
                >
                  Settle
                </Button>
              ) : (
                row.note
              ),
          },
        ]}
      />
      {chosen && <Settle issue={chosen} onClose={() => setChosen(null)} />}
      {sale && <SaleDialog saleId={sale} onClose={() => setSale(null)} />}
    </Card>
  );
}

const schema = z.object({
  note: z.string().trim().min(3, "Say what you found").max(500, "Use at most 500 characters"),
  batch_id: z.string(),
});

function Settle({ issue, onClose }: { issue: Issue; onClose: () => void }) {
  const { settings, can } = useOrganization();
  const save = useOrgWrite("post", "/sync/issues/{issue_id}/settle");
  const form = useZodForm(schema, { note: "", batch_id: "" });
  const isStock = issue.kind === "stock";
  const hasBatches = isStock && issue.details.track_batches === true && can("stock.approve");
  return (
    <FormDialog
      title={`Settle ${issue.sale_number}`}
      description={explain(issue, settings.currency)}
      form={form}
      success="Settled"
      onClose={onClose}
      onSubmit={({ note, batch_id }) =>
        save.mutateAsync({
          path: { issue_id: issue.id },
          body: { note, batch_id: batch_id || null },
        })
      }
    >
      {isStock && !hasBatches && (
        <Notice>
          This only records that you checked. To correct the stock itself, count the item or record
          the missing delivery.
        </Notice>
      )}
      {hasBatches && (
        <Field
          label="Which batch did the goods come from?"
          optional
          hint="If the batch is not listed, record its delivery first."
        >
          <BatchSelect
            branchId={issue.branch_id}
            variantId={String(issue.details.variant_id)}
            empty="Not known"
            {...form.register("batch_id")}
          />
        </Field>
      )}
      <Field label="What did you find?" error={form.formState.errors.note?.message}>
        <Input {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}
