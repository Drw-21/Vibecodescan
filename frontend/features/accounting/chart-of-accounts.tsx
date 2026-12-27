"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";
import { requiredText } from "@/lib/validation";

type Account = OrgResult<"get", "/accounts">[number];
const TYPES = {
  asset: "Has (asset)",
  liability: "Owes (liability)",
  equity: "Owner's (equity)",
  income: "Income",
  expense: "Expense",
} as const;

export function ChartOfAccounts() {
  const { settings, can } = useOrganization();
  const accounts = useOrgGet("/accounts");
  const balances = useOrgGet("/reports/trial-balance", {
    query: { day: today(settings.timezone) },
  });
  const byAccount = new Map(balances.data?.rows.map((row) => [row.account_id, row]));
  const lock = useOrgGet("/accounting-lock");
  const [open, setOpen] = useState<"add" | "lock" | Account | null>(null);
  const [shown, setShown] = useState<Account | null>(null);
  const balance = (account: Account, side: "debit" | "credit") => {
    const amount = byAccount.get(account.id)?.[side];
    return amount && fixed(amount) !== 0n ? formatMoney(amount, settings.currency) : "";
  };
  return (
    <div className="space-y-5">
      <Card className="flex flex-wrap items-center gap-4 p-5">
        <p className="flex-1 text-sm">
          {lock.data?.closed_through
            ? `The books are closed up to ${formatDate(lock.data.closed_through)}. Nothing can be recorded on or before that day.`
            : "The books are open. Close them after your accountant has checked a period, so it cannot change."}
        </p>
        {can("accounting.close") && (
          <Button variant="secondary" onClick={() => setOpen("lock")}>
            Close the books
          </Button>
        )}
      </Card>
      <Card>
        <CardHeader title="List of accounts">
          {can("accounting.post") && (
            <Button size="sm" onClick={() => setOpen("add")}>
              Add account
            </Button>
          )}
        </CardHeader>
        <DataTable
          label="List of accounts"
          rows={accounts.data}
          error={accounts.error}
          retry={() => void accounts.refetch()}
          rowKey={(row) => row.id}
          empty="No accounts"
          columns={[
            { header: "Code", cell: (row) => row.code },
            {
              header: "Name",
              cell: (row) => (
                <>
                  <Button variant="link" size="inline" onClick={() => setShown(row)}>
                    {row.name}
                  </Button>{" "}
                  {!row.is_active && <Badge>Inactive</Badge>}
                </>
              ),
            },
            { header: "Type", secondary: true, cell: (row) => TYPES[row.type] },
            { header: "Debit", align: "right", cell: (row) => balance(row, "debit") },
            { header: "Credit", align: "right", cell: (row) => balance(row, "credit") },
            {
              header: "Actions",
              align: "right",
              cell: (row) =>
                can("accounting.post") && (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Edit ${row.name}`}
                    onClick={() => setOpen(row)}
                  >
                    Edit
                  </Button>
                ),
            },
          ]}
          footer={
            balances.data && (
              <tr>
                <th scope="row" colSpan={2} className="px-5 py-3 text-left">
                  Total
                </th>
                <td className="hidden md:table-cell" />
                <td className="px-4 py-3 text-right">
                  {formatMoney(balances.data.total, settings.currency)}
                </td>
                <td className="px-4 py-3 text-right">
                  {formatMoney(balances.data.total, settings.currency)}
                </td>
                <td />
              </tr>
            )
          }
        />
      </Card>
      {open === "add" && <AddDialog onClose={() => setOpen(null)} />}
      {open === "lock" && (
        <LockDialog closed={lock.data?.closed_through ?? ""} onClose={() => setOpen(null)} />
      )}
      {open && typeof open === "object" && (
        <EditDialog account={open} onClose={() => setOpen(null)} />
      )}
      {shown && <LedgerDialog account={shown} onClose={() => setShown(null)} />}
    </div>
  );
}

function LedgerDialog({ account, onClose }: { account: Account; onClose: () => void }) {
  const { settings } = useOrganization();
  const period = usePeriod("month");
  const [offset, setOffset] = useState(0);
  const report = useOrgGet(
    "/reports/ledger/{account_id}",
    { path: { account_id: account.id }, query: { ...period.dates, offset, limit: 100 } },
    { enabled: period.isValid },
  );
  const money = (value: string) =>
    fixed(value) === 0n ? "" : formatMoney(value, settings.currency);
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={`${account.code} ${account.name}`}
      description={
        report.data
          ? `At the start: ${formatMoney(report.data.opening, settings.currency)}`
          : undefined
      }
    >
      <PeriodPicker
        {...period.props}
        onName={(name) => {
          setOffset(0);
          period.props.onName(name);
        }}
      />
      <DataTable
        label="Account lines"
        rows={report.data?.lines}
        error={report.error}
        retry={() => void report.refetch()}
        rowKey={(row) => row.id}
        empty="Nothing in this period"
        columns={[
          { header: "Date", cell: (row) => formatDate(row.entry_date) },
          { header: "What", cell: (row) => row.description },
          { header: "Debit", align: "right", cell: (row) => money(row.debit) },
          { header: "Credit", align: "right", cell: (row) => money(row.credit) },
          {
            header: "Balance",
            align: "right",
            secondary: true,
            cell: (row) => formatMoney(row.balance, settings.currency),
          },
        ]}
      />
      {(offset > 0 || report.data?.has_more) && (
        <div className="mt-3 flex justify-end gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={offset === 0}
            onClick={() => setOffset(offset - 100)}
          >
            Earlier
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={!report.data?.has_more}
            onClick={() => setOffset(offset + 100)}
          >
            Later
          </Button>
        </div>
      )}
    </Dialog>
  );
}

const addSchema = z.object({
  code: requiredText("Enter a code", 20),
  name: requiredText("Enter a name"),
  type: z.enum(["asset", "liability", "equity", "income", "expense"]),
  is_long_term: z.boolean(),
});

function AddDialog({ onClose }: { onClose: () => void }) {
  const create = useOrgWrite("post", "/accounts");
  const form = useZodForm(addSchema, { code: "", name: "", type: "expense", is_long_term: false });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="New account"
      form={form}
      success="Account added"
      onClose={onClose}
      onSubmit={(body) => create.mutateAsync({ body })}
    >
      <Field label="Name" error={errors.name?.message}>
        <Input autoFocus {...form.register("name")} />
      </Field>
      <Field label="Code" error={errors.code?.message}>
        <Input {...form.register("code")} />
      </Field>
      <Field label="Type">
        <Select {...form.register("type")}>
          {Object.entries(TYPES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      <Checkbox
        label="Kept for more than a year"
        hint="Such as a vehicle or a bank loan."
        {...form.register("is_long_term")}
      />
    </FormDialog>
  );
}

const editSchema = z.object({ name: requiredText("Enter a name"), is_active: z.boolean() });

function EditDialog({ account, onClose }: { account: Account; onClose: () => void }) {
  const update = useOrgWrite("patch", "/accounts/{account_id}");
  const form = useZodForm(editSchema, { name: account.name, is_active: account.is_active });
  return (
    <FormDialog
      title={`Edit ${account.name}`}
      form={form}
      success="Account saved"
      onClose={onClose}
      onSubmit={(values) =>
        update.mutateAsync({
          path: { account_id: account.id },
          body: account.system_key ? { name: values.name } : values,
        })
      }
    >
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input autoFocus {...form.register("name")} />
      </Field>
      {!account.system_key && <Checkbox label="Active" {...form.register("is_active")} />}
    </FormDialog>
  );
}

const lockSchema = z.object({ closed_through: z.string() });

function LockDialog({ closed, onClose }: { closed: string; onClose: () => void }) {
  const save = useOrgWrite("put", "/accounting-lock");
  const form = useZodForm(lockSchema, { closed_through: closed });
  return (
    <FormDialog
      title="Close the books"
      description="Leave the date empty to open them again. Every change is kept in the activity log."
      form={form}
      success="Books updated"
      onClose={onClose}
      onSubmit={({ closed_through }) =>
        save.mutateAsync({ body: { closed_through: closed_through || null } })
      }
    >
      <Field
        label="Closed up to and including"
        error={form.formState.errors.closed_through?.message}
      >
        <Input type="date" {...form.register("closed_through")} />
      </Field>
    </FormDialog>
  );
}
