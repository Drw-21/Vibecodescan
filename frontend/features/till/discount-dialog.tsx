"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { useOrganization } from "@/hooks/use-organization";
import { fixed, formatMoney, isNumber, multiply, roundMoney, type Fixed } from "@/lib/money";

export function DiscountDialog({
  before,
  onApply,
  onClose,
}: {
  before: Fixed;
  onApply: (amount: Fixed) => void;
  onClose: () => void;
}) {
  const { settings } = useOrganization();
  const [kind, setKind] = useState("amount");
  const [text, setText] = useState("");
  const value = text.replace(/[,\s]/g, "");
  const valid = isNumber(value) && fixed(value) >= 0n;
  const amount = !valid
    ? 0n
    : roundMoney(
        kind === "percent" ? multiply(before, fixed(value)) / 100n : fixed(value),
        settings.currency,
      );
  const tooMuch = amount > before;
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Discount on this sale">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (valid && !tooMuch) onApply(amount);
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type">
            <Select value={kind} onChange={(event) => setKind(event.target.value)}>
              <option value="amount">Amount ({settings.currency})</option>
              <option value="percent">Percent (%)</option>
            </Select>
          </Field>
          <Field label="Discount" error={tooMuch ? "This is more than the total" : undefined}>
            <Input
              autoFocus
              inputMode="decimal"
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </Field>
        </div>
        {valid && !tooMuch && (
          <p className="text-sm text-muted">
            New total: {formatMoney(before - amount, settings.currency)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={!valid || tooMuch}>
            Apply
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
