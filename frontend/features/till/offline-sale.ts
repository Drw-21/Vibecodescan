import type { useOrganization } from "@/hooks/use-organization";
import type { Session } from "@/hooks/use-session";
import { lastContact } from "@/lib/connection";
import { fixed, multiply, sum, toText, type Fixed } from "@/lib/money";
import type { Sale } from "@/lib/offline/database";
import { unitsOf } from "@/lib/offline/items";
import { offlineNumber, queueSale } from "@/lib/offline/sales";
import type { Cart, CartTotals } from "./cart";
import type { Customer } from "./customer-picker";
import type { Method } from "./methods";
import type { Device, Shift } from "./till-screen";

type Organization = ReturnType<typeof useOrganization>;
type OfflineMethod = Exclude<Method, "credit" | "loyalty">;

export interface Paid {
  method: Method;
  amount: string;
  reference: string | null;
}

/** Why this sale has to wait for the connection, or null if it can be made without one. */
export function offlineProblem(
  organization: Pick<Organization, "settings" | "can">,
  sale: { cart: Cart; totals: CartTotals; paid: Paid[]; restricted: boolean },
  now = Date.now(),
): string | null {
  const { settings, can } = organization;
  const last = lastContact();
  if (last && now - last.getTime() > settings.offline_limit_hours * 3_600_000) {
    return `This till has been offline for over ${settings.offline_limit_hours} hours. Connect it to continue.`;
  }
  if (sale.restricted) {
    return "Medicine that needs a prescription or a pharmacist can be sold only with a connection.";
  }
  if (sale.paid.some((row) => row.method === "credit" || row.method === "loyalty")) {
    return "Credit and loyalty points need a connection. Choose another way to pay.";
  }
  const full = sum(sale.totals.lines.map((line) => line.amount));
  const allowed = multiply(full, fixed(settings.cashier_discount_limit));
  if (sale.totals.discount > allowed && !can("sales.override")) {
    return "This discount needs a manager's approval, which needs a connection.";
  }
  return null;
}

/** Saves a finished sale on this device and returns its receipt. */
export async function sellOffline(
  organization: Organization,
  session: Session,
  sale: {
    key: string;
    device: Device;
    shift: Shift;
    cart: Cart;
    totals: CartTotals;
    customer: Customer | null;
    paid: Paid[];
    change: Fixed;
  },
): Promise<Sale> {
  const { id, branch, settings } = organization;
  const { cart, totals, customer, paid, change, shift } = sale;
  const now = new Date();
  const number = offlineNumber(branch.code, sale.device.code, now);
  const tendered = sum(paid.map((row) => fixed(row.amount)));
  const receipt: Sale = {
    id: sale.key,
    number,
    branch_id: branch.id,
    shift_id: shift.id,
    customer_id: customer?.id ?? null,
    customer_name: customer?.name ?? null,
    occurred_at: now.toISOString(),
    discount: toText(totals.discount),
    net: toText(totals.total - totals.tax),
    tax: toText(totals.tax),
    total: toText(totals.total),
    cost: null,
    tendered: toText(tendered),
    change: toText(change),
    returned_total: "0",
    points_earned: 0,
    note: null,
    created_by: session.user.id,
    is_offline: true,
    lines: cart.lines.map((line, index) => {
      const priced = totals.lines[index];
      const net = priced?.net ?? 0n;
      const tax = priced?.tax ?? 0n;
      return {
        id: line.item.id,
        pack_id: line.item.id,
        variant_id: line.item.variant_id,
        label: line.item.label,
        quantity: line.quantity,
        unit_price: line.item.price,
        discount: toText(priced?.discount ?? 0n),
        tax_rate: line.item.tax_rate,
        net: toText(net),
        tax: toText(tax),
        total: toText(net + tax),
        returned: "0",
        cost: null,
      };
    }),
    // As on the server, cash is what stayed in the drawer.
    payments: paid.map((row) => ({
      id: row.method,
      method: row.method,
      amount: row.method === "cash" ? toText(fixed(row.amount) - change) : row.amount,
      reference: row.reference,
      is_verified: false,
    })),
  };
  await queueSale({
    key: sale.key,
    organizationId: id,
    branchId: branch.id,
    shiftId: shift.id,
    userId: session.user.id,
    userName: session.user.full_name,
    createdAt: now.getTime(),
    units: cart.lines
      .filter((line) => !line.item.is_service)
      .map((line) => ({
        variantId: line.item.variant_id,
        units: unitsOf(line.quantity, line.item.units),
      })),
    receipt,
    body: {
      number,
      shift_id: shift.id,
      sold_by: session.user.id,
      customer_id: customer?.id ?? null,
      occurred_at: now.toISOString(),
      tax_inclusive: settings.prices_include_tax,
      discount: cart.discount,
      lines: cart.lines.map((line) => ({
        pack_id: line.item.id,
        quantity: line.quantity,
        unit_price: line.item.price,
        discount: line.discount,
        tax_rate: line.item.tax_rate,
      })),
      payments: paid.map((row) => ({ ...row, method: row.method as OfflineMethod })),
    },
  });
  return receipt;
}
