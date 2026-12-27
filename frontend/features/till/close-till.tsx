"use client";

import { useCallback, useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { useLive } from "@/hooks/use-live";
import { useOffline } from "@/hooks/use-offline";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization } from "@/hooks/use-organization";
import { useOrgWrite } from "@/hooks/use-organization";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { useQueryClient } from "@tanstack/react-query";
import { callOrg } from "@/lib/api";
import { fixed, formatMoney } from "@/lib/money";
import { unsent } from "@/lib/offline/sales";
import { amount, optionalText, positiveAmount } from "@/lib/validation";
import { METHOD_NAMES } from "./methods";
import type { Shift } from "./till-screen";

const closeSchema = z.object({ counted_cash: amount, note: optionalText(500) });

export function CloseTill({ shift, onClose }: { shift: Shift; onClose: () => void }) {
  const { id, settings } = useOrganization();
  const client = useQueryClient();
  const offline = useOffline();
  const [closed, setClosed] = useState<Shift | null>(null);
  const form = useZodForm(closeSchema, { counted_cash: "", note: "" });
  const { errors, isSubmitting } = form.formState;
  // The screen behind changes only after the person has read the result.
  const finish = () => {
    onClose();
    void client.invalidateQueries({ queryKey: ["organization", id] });
  };
  const waiting = useLive(
    useCallback(
      () =>
        unsent(id)
          .filter((sale) => sale.shiftId === shift.id)
          .count(),
      [id, shift.id],
    ),
  );
  if (offline || waiting) {
    return (
      <Dialog open onOpenChange={(open) => !open && onClose()} title="Close the till">
        <Notice tone="warning">
          {waiting
            ? `${waiting === 1 ? "1 sale is" : `${waiting} sales are`} waiting to be sent. The till can be closed once they are, so the cash count is right.`
            : "Closing the till needs a connection."}
        </Notice>
      </Dialog>
    );
  }
  if (closed) {
    const difference = fixed(closed.difference ?? "0");
    return (
      <Dialog open onOpenChange={(open) => !open && finish()} title="Till closed">
        <Notice tone={difference === 0n ? "good" : "warning"}>
          {difference === 0n
            ? "The cash is exactly right."
            : `The cash is ${formatMoney(difference < 0n ? -difference : difference, settings.currency)} ${difference < 0n ? "short" : "over"}.`}
        </Notice>
        <ShiftTotals shift={closed} />
        <div className="mt-4 flex justify-end">
          <Button onClick={finish}>Done</Button>
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Close the till"
      description="Count all the cash in the drawer, including what you started with."
    >
      <form
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit(async (values) => {
          try {
            setClosed(
              await callOrg("post", id, "/shifts/{shift_id}/close", {
                path: { shift_id: shift.id },
                body: values,
              }),
            );
          } catch (error) {
            showServerErrors(form, error);
          }
        })}
      >
        {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
        <Field label={`Cash counted (${settings.currency})`} error={errors.counted_cash?.message}>
          <Input autoFocus inputMode="decimal" {...form.register("counted_cash")} />
        </Field>
        <Field label="Note" optional error={errors.note?.message}>
          <Input {...form.register("note")} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={isSubmitting}>
            Close till
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ShiftTotals({ shift }: { shift: Shift }) {
  const { settings } = useOrganization();
  const money = (value: string | null) => formatMoney(value, settings.currency);
  const rows: [string, string][] = [
    ...shift.totals.map((row): [string, string] => [
      METHOD_NAMES[row.method] ?? row.method,
      money(row.amount),
    ]),
    ["Cash at the start", money(shift.opening_float)],
    ["Cash expected", money(shift.expected_cash)],
    ...(shift.counted_cash === null
      ? []
      : ([["Cash counted", money(shift.counted_cash)]] as [string, string][])),
  ];
  return (
    <dl className="mt-4 divide-y divide-line text-sm tabular-nums">
      {rows.map(([name, value]) => (
        <div key={name} className="flex justify-between py-2">
          <dt>{name}</dt>
          <dd className="font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const cashSchema = z.object({
  kind: z.enum(["to_bank", "from_bank", "to_owner"]),
  amount: positiveAmount,
  note: optionalText(500),
});

export function MoveCash({ shift, onClose }: { shift: Shift; onClose: () => void }) {
  const { settings } = useOrganization();
  const key = useOnceKey();
  const move = useOrgWrite("post", "/shifts/{shift_id}/cash");
  const form = useZodForm(cashSchema, { kind: "to_bank", amount: "", note: "" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Move cash"
      form={form}
      success="Cash recorded"
      onClose={onClose}
      onSubmit={(body) => move.mutateAsync({ key, path: { shift_id: shift.id }, body })}
    >
      <Field label="What happened?">
        <Select {...form.register("kind")}>
          <option value="to_bank">Taken to the bank</option>
          <option value="from_bank">Brought from the bank</option>
          <option value="to_owner">Taken by the owner</option>
        </Select>
      </Field>
      <Field label={`Amount (${settings.currency})`} error={errors.amount?.message}>
        <Input inputMode="decimal" {...form.register("amount")} />
      </Field>
      <Field label="Note" optional error={errors.note?.message}>
        <Input {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}
