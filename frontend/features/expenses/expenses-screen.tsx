"use client";

import { useState } from "react";
import { useWatch } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader, PageHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { METHOD_NAMES, MONEY_METHODS } from "@/features/till/methods";
import { useOpenShift } from "@/features/till/use-open-shift";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgGet, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate, today } from "@/lib/dates";
import { fixed, formatMoney } from "@/lib/money";
import { amount, optionalText, positiveAmount, requiredText } from "@/lib/validation";

type Expense = OrgResult<"get", "/expenses">["items"][number];
const STATUS: Record<string, React.ReactNode> = {
  pending: <Badge tone="warning">Waiting for approval</Badge>,
  approved: <Badge tone="good">Approved</Badge>,
  rejected: <Badge tone="danger">Rejected</Badge>,
  cancelled: <Badge>Cancelled</Badge>,
};

export function ExpensesScreen() {
  const { branch, can, settings } = useOrganization();
  const notify = useToast();
  const list = useOrgList("/expenses", { query: { branch_id: branch.id } });
  const decide = useOrgWrite("post", "/expenses/{expense_id}/decision");
  const [adding, setAdding] = useState(false);
  const [cancelling, setCancelling] = useState<Expense | null>(null);
  const choose = (expense: Expense, approve: boolean) =>
    decide.mutate(
      { path: { expense_id: expense.id }, body: { approve } },
      {
        onSuccess: () => notify(approve ? "Expense approved" : "Expense rejected"),
        onError: (error) => notify(error.message, "error"),
      },
    );
  return (
    <>
      <PageHeader title="Expenses" description={`For ${branch.name}`} />
      <Card>
        <CardHeader title={can("expenses.approve") ? "Expenses" : "My expenses"}>
          <Button size="sm" onClick={() => setAdding(true)}>
            Add expense
          </Button>
        </CardHeader>
        <DataTable
          label="Expenses"
          rowKey={(row) => row.id}
          empty="No expenses yet"
          {...list}
          columns={[
            {
              header: "Expense",
              cell: (row) => (
                <>
                  <p className="font-medium">{row.description}</p>
                  <p className="text-muted">
                    {[row.account_name, row.paid_to, formatDate(row.spent_on)]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </>
              ),
            },
            {
              header: "Paid with",
              secondary: true,
              cell: (row) => METHOD_NAMES[row.method as keyof typeof METHOD_NAMES],
            },
            {
              header: "Amount",
              align: "right",
              cell: (row) => formatMoney(fixed(row.net) + fixed(row.tax), settings.currency),
            },
            { header: "Status", cell: (row) => STATUS[row.status] },
            {
              header: "Actions",
              align: "right",
              cell: (row) =>
                can("expenses.approve") && (
                  <div className="flex justify-end gap-2">
                    {row.status === "pending" && (
                      <>
                        <Button size="sm" variant="ghost" onClick={() => choose(row, false)}>
                          Reject
                        </Button>
                        <Button size="sm" onClick={() => choose(row, true)}>
                          Approve
                        </Button>
                      </>
                    )}
                    {row.status === "approved" && (
                      <Button size="sm" variant="ghost" onClick={() => setCancelling(row)}>
                        Cancel
                      </Button>
                    )}
                  </div>
                ),
            },
          ]}
        />
      </Card>
      {adding && <ExpenseDialog onClose={() => setAdding(false)} />}
      {cancelling && <CancelDialog expense={cancelling} onClose={() => setCancelling(null)} />}
    </>
  );
}

const schema = z.object({
  description: requiredText("Say what it was for", 300),
  account_id: z.string().min(1, "Choose a category"),
  paid_to: optionalText(200),
  spent_on: z.string().min(1, "Enter the date"),
  net: positiveAmount,
  tax: amount,
  method: z.enum(MONEY_METHODS),
  reference: optionalText(100),
  from_till: z.boolean(),
});

function ExpenseDialog({ onClose }: { onClose: () => void }) {
  const { branch, settings, can } = useOrganization();
  const key = useOnceKey();
  const shift = useOpenShift();
  const categories = useOrgGet("/expense-categories");
  const create = useOrgWrite("post", "/expenses");
  const form = useZodForm(schema, {
    description: "",
    account_id: "",
    paid_to: "",
    spent_on: today(settings.timezone),
    net: "",
    tax: "0",
    method: "cash",
    reference: "",
    from_till: false,
  });
  const { errors } = form.formState;
  const cash = useWatch({ control: form.control, name: "method" }) === "cash";
  const approves = can("expenses.approve");
  return (
    <FormDialog
      title="New expense"
      description={
        approves
          ? undefined
          : "Someone who approves expenses checks it before it counts in the accounts."
      }
      form={form}
      success="Expense recorded"
      onClose={onClose}
      onSubmit={({ from_till, ...values }) =>
        create.mutateAsync({
          key,
          body: {
            ...values,
            branch_id: branch.id,
            shift_id: cash && from_till ? (shift?.id ?? null) : null,
          },
        })
      }
    >
      <Field label="What was it for?" error={errors.description?.message}>
        <Input autoFocus {...form.register("description")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Category" error={errors.account_id?.message}>
          <Select {...form.register("account_id")}>
            <option value="">Choose</option>
            {categories.data?.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Date" error={errors.spent_on?.message}>
          <Input type="date" max={today(settings.timezone)} {...form.register("spent_on")} />
        </Field>
        <Field
          label={`${settings.tax_registered ? "Amount before tax" : "Amount"} (${settings.currency})`}
          error={errors.net?.message}
        >
          <Input inputMode="decimal" {...form.register("net")} />
        </Field>
        {settings.tax_registered && (
          <Field label={`Tax (${settings.currency})`} error={errors.tax?.message}>
            <Input inputMode="decimal" {...form.register("tax")} />
          </Field>
        )}
        <Field label="Paid with">
          <Select {...form.register("method")}>
            {MONEY_METHODS.map((method) => (
              <option key={method} value={method}>
                {METHOD_NAMES[method]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Paid to" optional error={errors.paid_to?.message}>
          <Input {...form.register("paid_to")} />
        </Field>
        <Field label="Receipt or transaction number" optional error={errors.reference?.message}>
          <Input {...form.register("reference")} />
        </Field>
      </div>
      {approves && cash && shift && (
        <Checkbox label="Taken from this till's drawer" {...form.register("from_till")} />
      )}
    </FormDialog>
  );
}

const cancelSchema = z.object({
  reason: z.string().trim().min(3, "Give a reason").max(500, "Use at most 500 characters"),
});

function CancelDialog({ expense, onClose }: { expense: Expense; onClose: () => void }) {
  const cancel = useOrgWrite("post", "/expenses/{expense_id}/cancel");
  const form = useZodForm(cancelSchema, { reason: "" });
  return (
    <FormDialog
      title={`Cancel “${expense.description}”?`}
      description="The accounts are corrected with an opposite entry."
      form={form}
      danger
      submitLabel="Cancel expense"
      success="Expense cancelled"
      onClose={onClose}
      onSubmit={(body) => cancel.mutateAsync({ path: { expense_id: expense.id }, body })}
    >
      <Field label="Reason" error={form.formState.errors.reason?.message}>
        <Input autoFocus {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
