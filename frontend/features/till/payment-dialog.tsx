"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useSession } from "@/hooks/use-session";
import { ApiError, isUnreachable } from "@/lib/api";
import { isOffline } from "@/lib/connection";
import { anyRestricted } from "@/lib/offline/items";
import { fixed, formatMoney, isNumber, multiply, sum, toText, type Fixed } from "@/lib/money";
import { ApprovalFields, type Approval } from "./approval";
import type { Restriction } from "@/features/pharmacy/use-restrictions";
import type { Cart, CartTotals } from "./cart";
import type { Customer } from "./customer-picker";
import { HAS_REFERENCE, METHOD_NAMES, type Method } from "./methods";
import { offlineProblem, sellOffline } from "./offline-sale";
import type { Sale } from "./receipt";
import type { Device, Shift } from "./till-screen";

const SALE_TIMEOUT_MS = 10_000;

interface Row {
  method: Method;
  /** Empty means "whatever is left to pay". */
  amount: string;
  reference: string;
}

const clean = (text: string) => text.replace(/[,\s]/g, "");
const valueOf = (text: string) => (isNumber(clean(text)) ? fixed(clean(text)) : 0n);

export function PaymentDialog({
  cart,
  saleKey,
  totals,
  device,
  shift,
  customer,
  restrictions,
  onClose,
  onPrices,
  onDone,
}: {
  cart: Cart;
  /** Stays the same until the sale is finished, so a lost answer never makes two sales. */
  saleKey: string;
  totals: CartTotals;
  device: Device;
  shift: Shift;
  customer: Customer | null;
  /** What the law asks for, for items in this sale. */
  restrictions: Restriction[];
  onClose: () => void;
  onPrices: (prices: { pack_id: string; price: string }[]) => void;
  onDone: (sale: Sale) => void;
}) {
  const organization = useOrganization();
  const { settings, can } = organization;
  const session = useSession();
  const { total } = totals;
  const [saving, setSaving] = useState(false);
  const sell = useOrgWrite("post", "/sales");
  const [rows, setRows] = useState<Row[]>([{ method: "cash", amount: "", reference: "" }]);
  const [approval, setApproval] = useState<Approval>({ membership_id: "", pin: "" });
  const [needsApproval, setNeedsApproval] = useState<string | null>(null);
  const needsPrescription = restrictions.some((item) => item.needs_prescription);
  const needsPharmacist =
    restrictions.some((item) => item.needs_pharmacist) && !can("pharmacy.approve");
  const [prescription, setPrescription] = useState("");
  const [pharmacist, setPharmacist] = useState<Approval>({ membership_id: "", pin: "" });
  const incomplete = (value: Approval) => !value.membership_id || value.pin.length < 4;
  const busy = sell.isPending || saving;
  const [problem, setProblem] = useState<string | null>(null);
  const money = (value: Fixed) => formatMoney(value, settings.currency);

  const typed = sum(rows.map((row) => valueOf(row.amount)));
  const firstEmpty = rows.findIndex((row) => clean(row.amount) === "");
  const rest = total > typed ? total - typed : 0n;
  const amounts = rows.map((row, index) => (index === firstEmpty ? rest : valueOf(row.amount)));
  const paid = sum(amounts);
  const change = paid - total;
  const cash = sum(amounts.filter((_, index) => rows[index]?.method === "cash"));
  const invalid = rows.some((row) => clean(row.amount) !== "" && !isNumber(clean(row.amount)));

  const pointValue = fixed(settings.loyalty_point_value);
  const methods = (Object.keys(METHOD_NAMES) as Method[]).filter((method) => {
    if (method === "credit") return customer !== null;
    if (method === "loyalty")
      return customer !== null && pointValue > 0n && customer.loyalty_points > 0;
    return true;
  });
  const free = methods.filter((method) => !rows.some((row) => row.method === method));
  const unused = free[0];
  const edit = (index: number, value: Partial<Row>) =>
    setRows(rows.map((row, position) => (position === index ? { ...row, ...value } : row)));

  const submit = async () => {
    setProblem(null);
    const paid = rows
      .map((row, index) => ({
        method: row.method,
        amount: toText(amounts[index] ?? 0n),
        reference: row.reference.trim() || null,
      }))
      .filter((row) => fixed(row.amount) > 0n);

    /** The key stays the same, so a sale the server did receive is not made twice. */
    const saveHere = async () => {
      const restricted =
        restrictions.some((rule) => rule.needs_prescription || rule.needs_pharmacist) ||
        (await anyRestricted(
          organization.id,
          organization.branch.id,
          cart.lines.map((line) => line.item.id),
        ).catch(() => false));
      const wait = offlineProblem(organization, { cart, totals, paid, restricted });
      if (wait || !session.data) {
        setProblem(wait ?? "No connection. Check your internet and try again.");
        return;
      }
      setSaving(true);
      try {
        const sale = { key: saleKey, device, shift, cart, totals, customer, paid, change };
        onDone(await sellOffline(organization, session.data, sale));
      } catch {
        setProblem("This device could not save the sale. Do not hand over the goods yet.");
      } finally {
        setSaving(false);
      }
    };
    if (isOffline()) return saveHere();
    try {
      const sale = await sell.mutateAsync({
        key: saleKey,
        timeout: SALE_TIMEOUT_MS,
        body: {
          shift_id: shift.id,
          customer_id: customer?.id ?? null,
          discount: cart.discount,
          lines: cart.lines.map((line) => ({
            pack_id: line.item.id,
            quantity: line.quantity,
            unit_price: line.item.price,
            discount: line.discount,
          })),
          payments: paid,
          approval: needsApproval ? approval : null,
          approvals: needsPharmacist ? { pharmacist } : {},
          extras: needsPrescription ? { prescription: prescription.trim() } : {},
        },
      });
      onDone(sale);
    } catch (error) {
      if (isUnreachable(error)) {
        await saveHere();
      } else if (error instanceof ApiError && error.code === "price_changed") {
        onPrices(error.details.prices as { pack_id: string; price: string }[]);
      } else if (error instanceof ApiError && error.code === "approval_required") {
        setNeedsApproval(error.message);
      } else if (error instanceof ApiError && error.code === "idempotency_key_reused") {
        setProblem("This sale was already saved. Look for it under Sales before you try again.");
      } else {
        setProblem(error instanceof Error ? error.message : "The sale was not saved.");
      }
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !busy && onClose()} title="Payment">
      <form
        className="space-y-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <p className="text-center text-3xl font-semibold tabular-nums">{money(total)}</p>
        {problem && <Notice tone="danger">{problem}</Notice>}
        {rows.map((row, index) => (
          <div key={index} className="space-y-3 rounded-control border border-line p-3">
            <div className="flex items-end gap-2">
              <Field label="Paid with" className="flex-1">
                <Select
                  value={row.method}
                  onChange={(event) => edit(index, { method: event.target.value as Method })}
                >
                  {[row.method, ...free].map((method) => (
                    <option key={method} value={method}>
                      {METHOD_NAMES[method]}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={row.method === "cash" ? "Cash received" : "Amount"} className="flex-1">
                <Input
                  autoFocus={index === 0}
                  inputMode="decimal"
                  placeholder={index === firstEmpty ? toText(rest) : "0"}
                  value={row.amount}
                  onChange={(event) => edit(index, { amount: event.target.value })}
                />
              </Field>
              {rows.length > 1 && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove ${METHOD_NAMES[row.method]}`}
                  onClick={() => setRows(rows.filter((_, position) => position !== index))}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              )}
            </div>
            {HAS_REFERENCE.has(row.method) && (
              <Field
                label="Transaction number"
                optional
                hint="Written down only. BusinessOS does not check it with the provider."
              >
                <Input
                  value={row.reference}
                  maxLength={100}
                  onChange={(event) => edit(index, { reference: event.target.value })}
                />
              </Field>
            )}
            {row.method === "loyalty" && customer && (
              <p className="text-sm text-muted">
                {customer.loyalty_points} points, worth{" "}
                {money(multiply(fixed(customer.loyalty_points), pointValue))}
              </p>
            )}
          </div>
        ))}
        {unused && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setRows([...rows, { method: unused, amount: "", reference: "" }])}
          >
            <Plus className="size-4" aria-hidden />
            Split the payment
          </Button>
        )}
        <p role="status" className="text-center text-lg font-medium tabular-nums">
          {change > 0n
            ? cash >= change
              ? `Change: ${money(change)}`
              : "Only cash can be more than the total"
            : change < 0n
              ? `Still to pay: ${money(-change)}`
              : ""}
        </p>
        {needsPrescription && (
          <Field
            label="Prescription number"
            hint="From the Pharmacy page, such as RX-000012. A pharmacist records it first."
          >
            <Input
              value={prescription}
              autoComplete="off"
              onChange={(event) => setPrescription(event.target.value)}
            />
          </Field>
        )}
        {needsPharmacist && (
          <ApprovalFields
            who="Pharmacist"
            reason="A pharmacist must approve this sale."
            value={pharmacist}
            onChange={setPharmacist}
          />
        )}
        {needsApproval && (
          <ApprovalFields reason={needsApproval} value={approval} onChange={setApproval} />
        )}
        <Button
          type="submit"
          size="lg"
          className="w-full"
          busy={busy}
          disabled={
            invalid ||
            change < 0n ||
            change > cash ||
            (needsApproval !== null && incomplete(approval)) ||
            (needsPrescription && !prescription.trim()) ||
            (needsPharmacist && incomplete(pharmacist))
          }
        >
          Finish sale
        </Button>
      </form>
    </Dialog>
  );
}
