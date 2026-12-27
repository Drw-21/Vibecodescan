"use client";

import { Printer } from "lucide-react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { useOrganization } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney, formatNumber } from "@/lib/money";
import { METHOD_NAMES } from "./methods";

export type Sale = OrgResult<"get", "/sales/{sale_id}">;

export function Receipt({ sale }: { sale: Sale }) {
  const { settings, branches } = useOrganization();
  const branch = branches.find((item) => item.id === sale.branch_id);
  const money = (value: string | bigint) => formatMoney(value, settings.currency);
  return (
    <div className="mx-auto w-full max-w-[72mm] text-[13px] leading-snug tabular-nums">
      <div className="text-center">
        <p className="text-base font-semibold">{settings.name}</p>
        {[branch?.name, branch?.address ?? settings.address, branch?.phone ?? settings.phone]
          .filter(Boolean)
          .map((text) => (
            <p key={text}>{text}</p>
          ))}
        {settings.tax_number && <p>TIN: {settings.tax_number}</p>}
      </div>
      <p className="mt-3">{sale.number}</p>
      <p>{formatDateTime(sale.occurred_at, settings.timezone)}</p>
      {sale.customer_name && <p>{sale.customer_name}</p>}
      <ul className="my-3 space-y-1.5 border-y border-dashed border-line-strong py-2">
        {sale.lines.map((line) => (
          <li key={line.id}>
            <p>{line.label}</p>
            <p className="flex justify-between">
              <span>
                {formatNumber(line.quantity)} × {formatNumber(line.unit_price)}
              </span>
              <span>
                {formatNumber((fixed(line.quantity) * fixed(line.unit_price)) / fixed(1))}
              </span>
            </p>
          </li>
        ))}
      </ul>
      <dl className="space-y-0.5">
        {fixed(sale.discount) > 0n && <Total name="Discount" value={`−${money(sale.discount)}`} />}
        {fixed(sale.tax) > 0n && (
          <Total
            name={settings.prices_include_tax ? "Tax included" : "Tax"}
            value={money(sale.tax)}
          />
        )}
        <Total name="Total" value={money(sale.total)} strong />
        {sale.payments.map((payment) => (
          <Total
            key={payment.id}
            name={METHOD_NAMES[payment.method] ?? payment.method}
            value={money(
              payment.method === "cash" ? addChange(payment.amount, sale.change) : payment.amount,
            )}
          />
        ))}
        {fixed(sale.change) > 0n && <Total name="Change" value={money(sale.change)} />}
        {fixed(sale.returned_total) > 0n && (
          <Total name="Returned later" value={money(sale.returned_total)} />
        )}
      </dl>
      {sale.points_earned > 0 && <p className="mt-2">Points earned: {sale.points_earned}</p>}
      {settings.receipt_footer && (
        <p className="mt-3 text-center whitespace-pre-line">{settings.receipt_footer}</p>
      )}
    </div>
  );
}

const addChange = (cash: string, change: string) => {
  const value = fixed(cash) + fixed(change);
  return value;
};

function Total({ name, value, strong }: { name: string; value: string; strong?: boolean }) {
  return (
    <div
      className={strong ? "flex justify-between text-base font-semibold" : "flex justify-between"}
    >
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

/** Prints through the browser, so it works with any printer the computer or phone knows. */
export function PrintReceipt({ sale }: { sale: Sale }) {
  return (
    <>
      <Button variant="secondary" onClick={() => window.print()}>
        <Printer className="size-4" aria-hidden />
        Print receipt
      </Button>
      {createPortal(
        <div data-print className="hidden print:block">
          <Receipt sale={sale} />
        </div>,
        document.body,
      )}
    </>
  );
}

export function SaleDone({ sale, onClose }: { sale: Sale; onClose: () => void }) {
  const { settings } = useOrganization();
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Sale complete">
      {sale.is_offline && (
        <div className="mb-4">
          <Notice tone="warning">
            Saved on this device. It is sent when the connection is back.
          </Notice>
        </div>
      )}
      {fixed(sale.change) > 0n && (
        <p className="mb-4 rounded-control bg-brand-soft p-3 text-center text-xl font-semibold">
          Change: {formatMoney(sale.change, settings.currency)}
        </p>
      )}
      <div className="rounded-control border border-line p-4">
        <Receipt sale={sale} />
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <PrintReceipt sale={sale} />
        <Button autoFocus onClick={onClose}>
          Next sale
        </Button>
      </div>
    </Dialog>
  );
}
