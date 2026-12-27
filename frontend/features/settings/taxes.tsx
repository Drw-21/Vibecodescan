"use client";

import { Plus } from "lucide-react";
import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge, Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { fixed, formatPercent, ratio, toText } from "@/lib/money";
import { percent, requiredText } from "@/lib/validation";

type TaxCode = OrgResult<"get", "/tax-codes">[number];
const KINDS: Record<string, string> = {
  taxable: "Taxable",
  zero_rated: "Taxed at 0%",
  exempt: "Not taxed",
};

export function Taxes() {
  const { can } = useOrganization();
  const notify = useToast();
  const codes = useOrgGet("/tax-codes");
  const update = useOrgWrite("patch", "/tax-codes/{tax_code_id}");
  const [adding, setAdding] = useState(false);
  const [rating, setRating] = useState<TaxCode | null>(null);
  const manage = can("organization.manage");
  return (
    <div className="space-y-5">
      <Notice>
        Ask your accountant which rates apply to you. Rates here are used for sales, but the system
        does not decide what the law requires.
      </Notice>
      <Card>
        <CardHeader title="Tax types">
          {manage && (
            <Button size="sm" onClick={() => setAdding(true)}>
              <Plus className="size-4" aria-hidden /> Add tax type
            </Button>
          )}
        </CardHeader>
        <DataTable
          label="Tax types"
          rows={codes.data}
          rowKey={(row) => row.id}
          error={codes.error}
          retry={() => void codes.refetch()}
          empty="No tax types"
          columns={[
            {
              header: "Name",
              cell: (row) => (
                <>
                  {row.name} {row.is_default && <Badge tone="info">Usual</Badge>}
                </>
              ),
            },
            { header: "Kind", cell: (row) => KINDS[row.kind] ?? row.kind },
            {
              header: "Rate today",
              align: "right",
              cell: (row) => (row.kind === "taxable" ? formatPercent(row.current_rate) : "–"),
            },
            {
              header: "Since",
              secondary: true,
              cell: (row) => formatDate(row.rates[0]?.valid_from),
            },
            {
              header: "Actions",
              align: "right",
              cell: (row) =>
                manage && (
                  <div className="flex justify-end gap-4">
                    {row.kind === "taxable" && (
                      <Button variant="link" size="inline" onClick={() => setRating(row)}>
                        Change rate
                      </Button>
                    )}
                    {!row.is_default && (
                      <Button
                        variant="link"
                        size="inline"
                        onClick={() =>
                          update.mutate(
                            { path: { tax_code_id: row.id }, body: { is_default: true } },
                            { onError: (error) => notify(error.message, "error") },
                          )
                        }
                      >
                        Make usual
                      </Button>
                    )}
                  </div>
                ),
            },
          ]}
        />
      </Card>
      {adding && <TaxDialog onClose={() => setAdding(false)} />}
      {rating && <RateDialog code={rating} onClose={() => setRating(null)} />}
    </div>
  );
}

const toRate = (value: string) => toText(ratio(fixed(value), fixed(100)));
const day = z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Choose a date");
const codeSchema = z.object({
  name: requiredText("Enter a name, such as VAT", 100),
  kind: z.enum(["taxable", "zero_rated", "exempt"]),
  percent,
  valid_from: day,
});

function TaxDialog({ onClose }: { onClose: () => void }) {
  const { settings } = useOrganization();
  const create = useOrgWrite("post", "/tax-codes");
  const form = useZodForm(codeSchema, {
    name: "",
    kind: "taxable",
    percent: "0",
    valid_from: today(settings.timezone),
  });
  const { errors } = form.formState;
  const taxable = form.watch("kind") === "taxable";
  return (
    <FormDialog
      title="Add tax type"
      form={form}
      success="Tax type added"
      onClose={onClose}
      onSubmit={(values) =>
        create.mutateAsync({
          body: {
            name: values.name,
            kind: values.kind,
            rate: taxable ? { rate: toRate(values.percent), valid_from: values.valid_from } : null,
          },
        })
      }
    >
      <Field label="Name" error={errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      <Field label="Kind">
        <Select {...form.register("kind")}>
          {Object.entries(KINDS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      {taxable && (
        <div className="grid grid-cols-2 gap-4">
          <Field label="Rate (%)" error={errors.percent?.message}>
            <Input inputMode="decimal" {...form.register("percent")} />
          </Field>
          <Field label="Applies from" error={errors.valid_from?.message}>
            <Input type="date" {...form.register("valid_from")} />
          </Field>
        </div>
      )}
    </FormDialog>
  );
}

const rateSchema = z.object({ percent, valid_from: day });

function RateDialog({ code, onClose }: { code: TaxCode; onClose: () => void }) {
  const { settings } = useOrganization();
  const add = useOrgWrite("post", "/tax-codes/{tax_code_id}/rates");
  const form = useZodForm(rateSchema, { percent: "", valid_from: today(settings.timezone) });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={`New rate for ${code.name}`}
      description="Past sales keep the rate they were sold at."
      form={form}
      success="Rate saved"
      onClose={onClose}
      onSubmit={(values) =>
        add.mutateAsync({
          path: { tax_code_id: code.id },
          body: { rate: toRate(values.percent), valid_from: values.valid_from },
        })
      }
    >
      <Field label="Rate (%)" error={errors.percent?.message}>
        <Input inputMode="decimal" {...form.register("percent")} />
      </Field>
      <Field label="Applies from" error={errors.valid_from?.message}>
        <Input type="date" min={today(settings.timezone)} {...form.register("valid_from")} />
      </Field>
    </FormDialog>
  );
}
