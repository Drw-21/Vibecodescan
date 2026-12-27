"use client";

import { Minus, Percent, Plus, Trash2, UserRound, X } from "lucide-react";
import { useEffect, useReducer, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorState, Loading, Notice } from "@/components/ui/feedback";
import { Input } from "@/components/ui/field";
import { Card, PageHeader } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOffline } from "@/hooks/use-offline";
import { useOrganization } from "@/hooks/use-organization";
import { useRestrictions } from "@/features/pharmacy/use-restrictions";
import { useSearch } from "@/hooks/use-search";
import { cn } from "@/lib/cn";
import { fixed, formatMoney, formatNumber, isNumber, toText } from "@/lib/money";
import { changeCart, EMPTY_CART, priceCart, shortItems, type TillItem } from "./cart";
import { CloseTill, MoveCash } from "./close-till";
import { CustomerPicker, type Customer } from "./customer-picker";
import { DiscountDialog } from "./discount-dialog";
import { PaymentDialog } from "./payment-dialog";
import { SaleDone, type Sale } from "./receipt";
import type { Device, Shift } from "./till-screen";
import { useOfflinePreparation, useTillItems } from "./use-till-items";

type Open = "customer" | "discount" | "payment" | "close" | "cash" | null;

export function SellScreen({ device, shift }: { device: Device; shift: Shift }) {
  const { branch, settings, can } = useOrganization();
  const [cart, change] = useReducer(changeCart, EMPTY_CART);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [saleKey, setSaleKey] = useState(() => crypto.randomUUID());
  const [open, setOpen] = useState<Open>(null);
  const [done, setDone] = useState<Sale | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const { text, setText, search } = useSearch(150);
  const searchBox = useRef<HTMLDivElement>(null);
  const offline = useOffline();
  const { items, find } = useTillItems(search);
  useOfflinePreparation();
  const rules = useRestrictions();
  const totals = priceCart(cart, settings.prices_include_tax, settings.currency);
  const short = shortItems(cart);
  const money = (value: bigint | string) => formatMoney(value, settings.currency);
  const focusSearch = () => searchBox.current?.querySelector("input")?.focus();
  useEffect(focusSearch, []);

  const add = (item: TillItem) => {
    change({ type: "add", item });
    setText("");
    setMessage(null);
    focusSearch();
  };
  /** A barcode scanner types the code and presses Enter, faster than the search settles. */
  const scan = async () => {
    const code = text.trim();
    if (!code) return;
    try {
      const found = await find(code, 2);
      const exact = found.find((item) => item.barcode === code || item.sku === code);
      const only = exact ?? (found.length === 1 ? found[0] : undefined);
      if (only) add(only);
      else setMessage(found.length ? "Choose one of the items." : `Nothing matches “${code}”.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The search failed.");
    }
  };
  const startAgain = () => {
    change({ type: "clear" });
    setCustomer(null);
    setDone(null);
    setOpen(null);
    setSaleKey(crypto.randomUUID());
    focusSearch();
  };

  return (
    <>
      <PageHeader
        title="Till"
        description={`${device.name} at ${branch.name}`}
        actions={
          <>
            {can("shifts.manage") && (
              <Button variant="secondary" onClick={() => setOpen("cash")}>
                Move cash
              </Button>
            )}
            <Button variant="secondary" onClick={() => setOpen("close")}>
              Close till
            </Button>
          </>
        }
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <section aria-label="Items">
          <div ref={searchBox} className="mb-3">
            <SearchBox
              label="Scan a barcode or search"
              className="max-w-none"
              value={text}
              onText={setText}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  void scan();
                }
              }}
            />
          </div>
          {offline && (
            <div className="mb-3">
              <Notice tone="warning" title="No connection">
                You can keep selling. Stock shown is from before the connection was lost, so another
                till may have sold some of it.
              </Notice>
            </div>
          )}
          <p role="status" className="text-sm text-warning empty:hidden">
            {message}
          </p>
          {items.error && !items.data ? (
            <ErrorState error={items.error} retry={() => void items.refetch()} />
          ) : !items.data ? (
            <Loading label="Loading items" />
          ) : items.data.length === 0 ? (
            <EmptyState title={search ? `Nothing matches “${search}”` : "No products yet"} />
          ) : (
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
              {items.data.map((item) => {
                const none = !item.is_service && fixed(item.sellable) < fixed(item.units);
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => add(item)}
                      className="flex h-full min-h-24 w-full flex-col justify-between gap-2 rounded-card border border-line bg-surface p-3 text-left hover:border-brand"
                    >
                      <span className="text-sm leading-snug font-medium">{item.label}</span>
                      <span>
                        <span className="block font-semibold tabular-nums">
                          {money(item.price)}
                        </span>
                        {!item.is_service && (
                          <span className={cn("text-xs text-muted", none && "text-danger")}>
                            {none
                              ? "Out of stock"
                              : `${formatNumber(item.sellable)} ${item.unit} left`}
                          </span>
                        )}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <Card className="lg:sticky lg:top-20" aria-label="This sale">
          <div className="flex items-center justify-between gap-2 border-b border-line p-3">
            <Button variant="ghost" size="sm" onClick={() => setOpen("customer")}>
              <UserRound className="size-4" aria-hidden />
              {customer ? customer.name : "Add customer"}
            </Button>
            {cart.lines.length > 0 && (
              <Button variant="ghost" size="sm" onClick={startAgain}>
                <X className="size-4" aria-hidden />
                Clear
              </Button>
            )}
          </div>
          {cart.lines.length === 0 ? (
            <EmptyState title="Nothing added yet">Scan a barcode or choose an item.</EmptyState>
          ) : (
            <ul className="max-h-[45dvh] divide-y divide-line overflow-y-auto">
              {cart.lines.map((line, index) => (
                <CartRow
                  key={line.item.id}
                  label={line.item.label}
                  rule={rules.get(line.item.variant_id)?.class_name}
                  price={money(line.item.price)}
                  total={money((totals.lines[index]?.amount ?? 0n) - fixed(line.discount))}
                  quantity={line.quantity}
                  onQuantity={(quantity) =>
                    change({ type: "change", packId: line.item.id, quantity })
                  }
                  onRemove={() => change({ type: "remove", packId: line.item.id })}
                />
              ))}
            </ul>
          )}
          <div className="space-y-3 border-t border-line p-4">
            {short.length > 0 && (
              <Notice tone="warning">Not enough in stock: {short.join(", ")}</Notice>
            )}
            <dl className="space-y-1 text-sm tabular-nums">
              {totals.discount > 0n && (
                <div className="flex justify-between">
                  <dt>Discount</dt>
                  <dd>−{money(totals.discount)}</dd>
                </div>
              )}
              {totals.tax > 0n && (
                <div className="flex justify-between text-muted">
                  <dt>{settings.prices_include_tax ? "Tax included" : "Tax"}</dt>
                  <dd>{money(totals.tax)}</dd>
                </div>
              )}
              <div className="flex items-baseline justify-between text-xl font-semibold">
                <dt>Total</dt>
                <dd>{money(totals.total)}</dd>
              </div>
            </dl>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="lg"
                className="px-4"
                aria-label="Discount"
                disabled={cart.lines.length === 0}
                onClick={() => setOpen("discount")}
              >
                <Percent className="size-5" aria-hidden />
              </Button>
              <Button
                size="lg"
                className="flex-1"
                disabled={cart.lines.length === 0}
                onClick={() => setOpen("payment")}
              >
                Take payment
              </Button>
            </div>
          </div>
        </Card>
      </div>

      {open === "customer" && (
        <CustomerPicker
          onClose={() => setOpen(null)}
          onPick={(picked) => {
            setCustomer(picked);
            setOpen(null);
          }}
        />
      )}
      {open === "discount" && (
        <DiscountDialog
          before={totals.total + fixed(cart.discount)}
          onClose={() => setOpen(null)}
          onApply={(amount) => {
            change({ type: "discount", amount: toText(amount) });
            setOpen(null);
          }}
        />
      )}
      {open === "payment" && (
        <PaymentDialog
          cart={cart}
          saleKey={saleKey}
          totals={totals}
          device={device}
          shift={shift}
          customer={customer}
          restrictions={cart.lines.flatMap((line) => rules.get(line.item.variant_id) ?? [])}
          onClose={() => setOpen(null)}
          onPrices={(prices) => {
            change({ type: "prices", prices });
            setOpen(null);
            setMessage("Some prices had changed. Check the new total.");
          }}
          onDone={(sale) => {
            setOpen(null);
            setDone(sale);
          }}
        />
      )}
      {open === "close" && <CloseTill shift={shift} onClose={() => setOpen(null)} />}
      {open === "cash" && <MoveCash shift={shift} onClose={() => setOpen(null)} />}
      {done && <SaleDone sale={done} onClose={startAgain} />}
    </>
  );
}

function CartRow({
  label,
  rule,
  price,
  total,
  quantity,
  onQuantity,
  onRemove,
}: {
  label: string;
  rule?: string;
  price: string;
  total: string;
  quantity: string;
  onQuantity: (quantity: string) => void;
  onRemove: () => void;
}) {
  // Holds what is being typed, such as "" or "2.", until it is a real quantity.
  const [typing, setTyping] = useState<string | null>(null);
  const step = (by: number) => {
    const next = fixed(quantity) + fixed(by);
    if (next > 0n) onQuantity(toText(next));
    else onRemove();
  };
  return (
    <li className="p-3">
      <div className="flex justify-between gap-3 text-sm">
        <div>
          <p className="font-medium">
            {label} {rule && <Badge tone="warning">{rule}</Badge>}
          </p>
          <p className="text-muted tabular-nums">{price}</p>
        </div>
        <p className="font-medium whitespace-nowrap tabular-nums">{total}</p>
      </div>
      <div className="mt-2 flex items-center gap-1">
        <Button
          variant="secondary"
          size="icon"
          aria-label={`One less ${label}`}
          onClick={() => step(-1)}
        >
          <Minus className="size-4" aria-hidden />
        </Button>
        <Input
          className="w-16 text-center"
          inputMode="decimal"
          aria-label={`Quantity of ${label}`}
          value={typing ?? formatNumber(quantity)}
          onChange={(event) => {
            const value = event.target.value.replace(/,/g, "");
            setTyping(value);
            if (/^\d+(\.\d{1,3})?$/.test(value) && isNumber(value) && fixed(value) > 0n) {
              onQuantity(value);
            }
          }}
          onBlur={() => setTyping(null)}
        />
        <Button
          variant="secondary"
          size="icon"
          aria-label={`One more ${label}`}
          onClick={() => step(1)}
        >
          <Plus className="size-4" aria-hidden />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="ml-auto"
          aria-label={`Remove ${label}`}
          onClick={onRemove}
        >
          <Trash2 className="size-4" aria-hidden />
        </Button>
      </div>
    </li>
  );
}
