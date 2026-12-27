"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { useFieldArray } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatNumber, toText } from "@/lib/money";
import { amount, positiveAmount } from "@/lib/validation";
import { ItemPicker } from "./item-picker";

type Transfer = OrgResult<"get", "/stock/transfers">["items"][number];
const STATUS: Record<string, React.ReactNode> = {
  in_transit: <Badge tone="warning">On the way</Badge>,
  received: <Badge tone="good">Received</Badge>,
  cancelled: <Badge>Cancelled</Badge>,
};

export function Transfers() {
  const { can, branch, branches, settings } = useOrganization();
  const notify = useToast();
  const list = useOrgList("/stock/transfers");
  const cancel = useOrgWrite("post", "/stock/transfers/{transfer_id}/cancel");
  const [sending, setSending] = useState(false);
  const [receiving, setReceiving] = useState<Transfer | null>(null);
  const name = (id: string) => branches.find((item) => item.id === id)?.name ?? "Another branch";
  return (
    <Card>
      <CardHeader title="Moves between branches">
        {can("stock.transfer") && (
          <Button size="sm" onClick={() => setSending(true)}>
            Send stock
          </Button>
        )}
      </CardHeader>
      <DataTable
        label="Moves between branches"
        rowKey={(row) => row.id}
        empty="Nothing sent yet"
        {...list}
        columns={[
          {
            header: "Move",
            cell: (row) => (
              <>
                <p className="font-medium">
                  {name(row.from_branch_id)} to {name(row.to_branch_id)}
                </p>
                <p className="text-muted">
                  {row.number} · {formatDateTime(row.created_at, settings.timezone)}
                </p>
              </>
            ),
          },
          {
            header: "Items",
            cell: (row) => (
              <ul>
                {row.lines.slice(0, 3).map((line) => (
                  <li key={line.id}>
                    {line.label}: {formatNumber(line.quantity)}
                  </li>
                ))}
                {row.lines.length > 3 && (
                  <li className="text-muted">and {row.lines.length - 3} more</li>
                )}
              </ul>
            ),
          },
          { header: "Status", cell: (row) => STATUS[row.status] },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              row.status === "in_transit" &&
              can("stock.transfer") && (
                <div className="flex justify-end gap-2">
                  {row.to_branch_id === branch.id && (
                    <Button size="sm" onClick={() => setReceiving(row)}>
                      Receive
                    </Button>
                  )}
                  {row.from_branch_id === branch.id && (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={cancel.isPending}
                      onClick={() =>
                        cancel.mutate(
                          { path: { transfer_id: row.id } },
                          {
                            onSuccess: () => notify("Cancelled, and stock put back"),
                            onError: (error) => notify(error.message, "error"),
                          },
                        )
                      }
                    >
                      Cancel
                    </Button>
                  )}
                </div>
              ),
          },
        ]}
      />
      {sending && <SendDialog onClose={() => setSending(false)} />}
      {receiving && <ReceiveDialog transfer={receiving} onClose={() => setReceiving(null)} />}
    </Card>
  );
}

const sendSchema = z.object({
  to_branch_id: z.string().min(1, "Choose a branch"),
  note: z.string().trim().max(500),
  lines: z
    .array(
      z.object({
        variant_id: z.string(),
        label: z.string(),
        unit: z.string(),
        quantity: positiveAmount,
      }),
    )
    .min(1, "Add at least one item"),
});

function SendDialog({ onClose }: { onClose: () => void }) {
  const { branch, branches } = useOrganization();
  const key = useOnceKey();
  const send = useOrgWrite("post", "/stock/transfers");
  const form = useZodForm(sendSchema, { to_branch_id: "", note: "", lines: [] });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Send stock"
      description={`From ${branch.name}. Stock leaves now, and arrives when the other branch confirms.`}
      form={form}
      size="lg"
      submitLabel="Send"
      success="Stock sent"
      onClose={onClose}
      onSubmit={(values) =>
        send.mutateAsync({
          key,
          body: {
            from_branch_id: branch.id,
            to_branch_id: values.to_branch_id,
            note: values.note || null,
            lines: values.lines.map(({ variant_id, quantity }) => ({ variant_id, quantity })),
          },
        })
      }
    >
      <Field label="Send to" error={errors.to_branch_id?.message}>
        <Select {...form.register("to_branch_id")}>
          <option value="">Choose a branch</option>
          {branches
            .filter((item) => item.id !== branch.id)
            .map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
        </Select>
      </Field>
      <ItemPicker
        branchId={branch.id}
        onPick={(item) =>
          lines.append({ variant_id: item.id, label: item.label, unit: item.unit, quantity: "" })
        }
      />
      {errors.lines?.message && <p className="text-sm text-danger">{errors.lines.message}</p>}
      <ul className="space-y-3">
        {lines.fields.map((line, index) => (
          <li key={line.id} className="flex items-end gap-3">
            <Field
              className="flex-1"
              label={`${line.label} (${line.unit})`}
              error={errors.lines?.[index]?.quantity?.message}
            >
              <Input inputMode="decimal" {...form.register(`lines.${index}.quantity`)} />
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
      <Field label="Note" optional>
        <Input {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}

const receiveSchema = z.object({
  lines: z.array(z.object({ line_id: z.string(), label: z.string(), received: amount })),
});

function ReceiveDialog({ transfer, onClose }: { transfer: Transfer; onClose: () => void }) {
  const receive = useOrgWrite("post", "/stock/transfers/{transfer_id}/receive");
  const form = useZodForm(receiveSchema, {
    lines: transfer.lines.map((line) => ({
      line_id: line.id,
      label: `${line.label}${line.batch_number ? ` (${line.batch_number})` : ""}`,
      received: toText(fixed(line.quantity)),
    })),
  });
  return (
    <FormDialog
      title={`Receive ${transfer.number}`}
      description="Change a number if some did not arrive. The difference is recorded as a loss."
      form={form}
      submitLabel="Confirm arrival"
      success="Stock received"
      onClose={onClose}
      onSubmit={({ lines }) =>
        receive.mutateAsync({
          path: { transfer_id: transfer.id },
          body: { lines: lines.map(({ line_id, received }) => ({ line_id, received })) },
        })
      }
    >
      {transfer.lines.map((line, index) => (
        <Field
          key={line.id}
          label={form.getValues(`lines.${index}.label`)}
          hint={`${formatNumber(line.quantity)} sent`}
          error={form.formState.errors.lines?.[index]?.received?.message}
        >
          <Input inputMode="decimal" {...form.register(`lines.${index}.received`)} />
        </Field>
      ))}
    </FormDialog>
  );
}
