"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { ApprovalFields, type Approval } from "@/features/till/approval";
import { METHOD_NAMES, MONEY_METHODS, type Method } from "@/features/till/methods";
import type { Sale } from "@/features/till/receipt";
import { useOpenShift } from "@/features/till/use-open-shift";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { ApiError } from "@/lib/api";
import {
  fixed,
  formatMoney,
  formatNumber,
  isNumber,
  multiply,
  ratio,
  roundMoney,
  sum,
  toText,
} from "@/lib/money";

export function RefundDialog({ sale, onClose }: { sale: Sale; onClose: () => void }) {
  const { settings, can } = useOrganization();
  const notify = useToast();
  const key = useOnceKey();
  const shift = useOpenShift();
  const send = useOrgWrite("post", "/sales/{sale_id}/returns");
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [restock, setRestock] = useState(false);
  const [reason, setReason] = useState("");
  const paidWith = sale.payments.map((payment) => payment.method as Method);
  const isMoney = (method: string) => (MONEY_METHODS as readonly string[]).includes(method);
  const [method, setMethod] = useState<Method>(paidWith[0] ?? "cash");
  const [approval, setApproval] = useState<Approval>({ membership_id: "", pin: "" });
  const [problem, setProblem] = useState<string | null>(null);

  const lines = sale.lines.flatMap((line) => {
    const text = (quantities[line.id] ?? "").replace(/,/g, "");
    if (!isNumber(text) || fixed(text) <= 0n) return [];
    return [{ line, quantity: fixed(text) }];
  });
  // The last items of a line give back exactly what is left; the server confirms the amount.
  const [exact, setExact] = useState<string | null>(null);
  const estimate = sum(
    lines.map(({ line, quantity }) =>
      roundMoney(
        ratio(multiply(fixed(line.total), quantity), fixed(line.quantity)),
        settings.currency,
      ),
    ),
  );
  const total = exact === null ? estimate : fixed(exact);
  const tooMany = lines.some(
    ({ line, quantity }) => quantity > fixed(line.quantity) - fixed(line.returned),
  );
  const methods = [
    ...(paidWith.some(isMoney) ? MONEY_METHODS : []),
    ...paidWith.filter((item) => !isMoney(item)),
  ];
  const needsPin = !can("sales.refund");

  const submit = async (amount: string) => {
    setProblem(null);
    try {
      await send.mutateAsync({
        key: `${key}-${amount}`,
        path: { sale_id: sale.id },
        body: {
          reason,
          shift_id: shift?.id ?? null,
          lines: lines.map(({ line, quantity }) => ({
            sale_line_id: line.id,
            quantity: toText(quantity),
            restock,
          })),
          refunds: [{ method, amount }],
          approval: needsPin ? approval : null,
        },
      });
      notify("Return recorded");
      onClose();
    } catch (error) {
      if (error instanceof ApiError && error.code === "refund_mismatch") {
        setExact(String(error.details.total));
        setProblem("Rounding changed the amount slightly. Check it, then confirm again.");
      } else {
        setProblem(error instanceof Error ? error.message : "The return was not saved.");
      }
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !send.isPending && onClose()}
      title="Return items"
      description={`From ${sale.number}`}
    >
      <form
        noValidate
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit(toText(total));
        }}
      >
        {problem && <Notice tone="danger">{problem}</Notice>}
        {sale.lines
          .filter((line) => fixed(line.returned) < fixed(line.quantity))
          .map((line) => (
            <Field
              key={line.id}
              label={line.label}
              hint={`${formatNumber(fixed(line.quantity) - fixed(line.returned))} can be returned`}
            >
              <Input
                inputMode="decimal"
                placeholder="0"
                value={quantities[line.id] ?? ""}
                onChange={(event) => {
                  setExact(null);
                  setQuantities({ ...quantities, [line.id]: event.target.value });
                }}
              />
            </Field>
          ))}
        {tooMany && <p className="text-sm text-danger">This is more than was sold.</p>}
        <Checkbox
          label="Put back on the shelf"
          hint="Only if the goods can be sold again. Returned medicines usually cannot."
          checked={restock}
          onChange={(event) => setRestock(event.target.checked)}
        />
        <Field label="Reason">
          <Input
            value={reason}
            maxLength={500}
            onChange={(event) => setReason(event.target.value)}
          />
        </Field>
        <Field label="Give back as">
          <Select value={method} onChange={(event) => setMethod(event.target.value as Method)}>
            {methods.map((item) => (
              <option key={item} value={item}>
                {item === "credit" ? "Less debt" : METHOD_NAMES[item]}
              </option>
            ))}
          </Select>
        </Field>
        {method === "cash" && !shift && (
          <Notice tone="warning">Open a till first to give cash back.</Notice>
        )}
        {needsPin && (
          <ApprovalFields
            reason="A refund needs a manager's approval."
            value={approval}
            onChange={setApproval}
          />
        )}
        <Button
          type="submit"
          size="lg"
          variant="danger"
          className="w-full"
          busy={send.isPending}
          disabled={
            lines.length === 0 ||
            tooMany ||
            reason.trim().length < 3 ||
            (needsPin && (!approval.membership_id || approval.pin.length < 4))
          }
        >
          Give back {formatMoney(total, settings.currency)}
        </Button>
      </form>
    </Dialog>
  );
}
