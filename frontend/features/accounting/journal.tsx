"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useFieldArray, useWatch } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { fixed, formatMoney, isNumber, sum } from "@/lib/money";
import { optionalAmount, requiredText } from "@/lib/validation";

type Entry = OrgResult<"get", "/journal">["items"][number];

export function Journal() {
  const { settings, can } = useOrganization();
  const period = usePeriod("month");
  const accounts = useOrgGet("/accounts");
  const names = new Map(accounts.data?.map((account) => [account.id, account.name]));
  const list = useOrgList("/journal", { query: period.isValid ? period.dates : {} });
  const [adding, setAdding] = useState(false);
  const [reversing, setReversing] = useState<Entry | null>(null);
  return (
    <Card>
      <CardHeader title="Journal">
        <div className="flex flex-wrap items-center gap-2">
          <PeriodPicker {...period.props} />
          {can("accounting.post") && <Button onClick={() => setAdding(true)}>New entry</Button>}
        </div>
      </CardHeader>
      <DataTable
        label="Journal"
        rowKey={(row) => row.id}
        empty="No entries in this period"
        {...list}
        columns={[
          { header: "Date", cell: (row) => formatDate(row.entry_date) },
          {
            header: "Entry",
            cell: (row) => (
              <>
                <p className="font-medium">
                  {row.description} {row.reversed && <Badge>Reversed</Badge>}
                </p>
                <ul className="mt-1 text-muted">
                  {row.lines.map((line, index) => (
                    <li key={index} className="flex justify-between gap-4">
                      <span>
                        {names.get(line.account_id) ?? "…"}
                        {fixed(line.credit) > 0n && " (credit)"}
                      </span>
                      <span className="whitespace-nowrap">
                        {formatMoney(
                          fixed(line.debit) > 0n ? line.debit : line.credit,
                          settings.currency,
                        )}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            ),
          },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              row.source_type === "manual" && !row.reversed && can("accounting.post") ? (
                <Button size="sm" variant="ghost" onClick={() => setReversing(row)}>
                  Reverse
                </Button>
              ) : null,
          },
        ]}
      />
      {adding && <EntryDialog onClose={() => setAdding(false)} />}
      {reversing && <ReverseDialog entry={reversing} onClose={() => setReversing(null)} />}
    </Card>
  );
}

const total = (values: string[]) => sum(values.filter(isNumber).map((value) => fixed(value)));

const entrySchema = z
  .object({
    entry_date: z.string().min(1, "Enter the date"),
    description: requiredText("Say what this is for", 500),
    lines: z.array(
      z.object({
        account_id: z.string().min(1, "Choose an account"),
        debit: optionalAmount,
        credit: optionalAmount,
      }),
    ),
  })
  .superRefine(({ lines }, context) => {
    lines.forEach((line, index) => {
      if (fixed(line.debit ?? "0") > 0n === fixed(line.credit ?? "0") > 0n) {
        context.addIssue({
          code: "custom",
          path: ["lines", index, "debit"],
          message: "Enter a debit or a credit",
        });
      }
    });
    if (
      total(lines.map((line) => line.debit ?? "")) !== total(lines.map((line) => line.credit ?? ""))
    ) {
      context.addIssue({
        code: "custom",
        path: ["lines"],
        message: "Debits and credits must be equal",
      });
    }
  });
const EMPTY_LINE = { account_id: "", debit: "", credit: "" };

function EntryDialog({ onClose }: { onClose: () => void }) {
  const { settings } = useOrganization();
  const key = useOnceKey();
  const accounts = useOrgGet("/accounts");
  const post = useOrgWrite("post", "/journal");
  const form = useZodForm(entrySchema, {
    entry_date: today(settings.timezone),
    description: "",
    lines: [EMPTY_LINE, EMPTY_LINE],
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const values = useWatch({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  const open = accounts.data?.filter((account) => account.is_active && !account.is_control);
  const problem = errors.lines?.root?.message ?? errors.lines?.message;
  return (
    <FormDialog
      title="New entry"
      description="For things the system does not record by itself, such as money the owner puts in or a loan. It cannot be edited later, only reversed."
      size="lg"
      form={form}
      success="Entry recorded"
      onClose={onClose}
      onSubmit={({ lines: rows, ...rest }) =>
        post.mutateAsync({
          key,
          body: {
            ...rest,
            lines: rows.map((row) => ({
              account_id: row.account_id,
              debit: row.debit ?? "0",
              credit: row.credit ?? "0",
            })),
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-[10rem_1fr]">
        <Field label="Date" error={errors.entry_date?.message}>
          <Input type="date" {...form.register("entry_date")} />
        </Field>
        <Field label="What is it for?" error={errors.description?.message}>
          <Input {...form.register("description")} />
        </Field>
      </div>
      <ul className="space-y-4">
        {lines.fields.map((line, index) => (
          <li
            key={line.id}
            className="grid grid-cols-[1fr_1fr_auto] items-end gap-3 sm:grid-cols-[2fr_1fr_1fr_auto]"
          >
            <Field
              label="Account"
              className="col-span-3 sm:col-span-1"
              error={errors.lines?.[index]?.account_id?.message}
            >
              <Select {...form.register(`lines.${index}.account_id`)}>
                <option value="">Choose</option>
                {open?.map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.code} {account.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Debit" error={errors.lines?.[index]?.debit?.message}>
              <Input inputMode="decimal" {...form.register(`lines.${index}.debit`)} />
            </Field>
            <Field label="Credit" error={errors.lines?.[index]?.credit?.message}>
              <Input inputMode="decimal" {...form.register(`lines.${index}.credit`)} />
            </Field>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Remove line"
              disabled={lines.fields.length <= 2}
              onClick={() => lines.remove(index)}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="secondary" size="sm" onClick={() => lines.append(EMPTY_LINE)}>
          Add line
        </Button>
        <p className="text-sm">
          Debits {formatMoney(total(values.map((row) => row.debit)), settings.currency)}, credits{" "}
          {formatMoney(total(values.map((row) => row.credit)), settings.currency)}
        </p>
      </div>
      {problem && <p className="text-sm text-danger">{problem}</p>}
    </FormDialog>
  );
}

const reverseSchema = z.object({
  reason: z.string().trim().min(3, "Give a reason").max(400, "Use at most 400 characters"),
});

function ReverseDialog({ entry, onClose }: { entry: Entry; onClose: () => void }) {
  const reverse = useOrgWrite("post", "/journal/{entry_id}/reverse");
  const form = useZodForm(reverseSchema, { reason: "" });
  return (
    <FormDialog
      title="Reverse this entry?"
      description={`Adds an opposite entry for “${entry.description}”. Both stay in the journal.`}
      form={form}
      danger
      submitLabel="Reverse"
      success="Entry reversed"
      onClose={onClose}
      onSubmit={(body) => reverse.mutateAsync({ path: { entry_id: entry.id }, body })}
    >
      <Field label="Reason" error={form.formState.errors.reason?.message}>
        <Input autoFocus {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
