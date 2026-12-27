"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SearchBox } from "@/components/ui/search-box";
import { CustomerDialog } from "@/features/customers/customer-dialog";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import type { OrgResult } from "@/lib/api";
import { fixed, formatMoney } from "@/lib/money";

export type Customer = OrgResult<"get", "/customers">["items"][number];

export function CustomerPicker({
  onPick,
  onClose,
}: {
  onPick: (customer: Customer | null) => void;
  onClose: () => void;
}) {
  const { settings, can } = useOrganization();
  const { text, setText, search } = useSearch();
  const [adding, setAdding] = useState(false);
  const found = useOrgGet("/customers", { query: { search, limit: 8 } });
  if (adding) {
    return <CustomerDialog onClose={() => setAdding(false)} onSaved={onPick} />;
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title="Choose a customer">
      <SearchBox
        autoFocus
        label="Search by name or phone"
        className="max-w-none"
        value={text}
        onText={setText}
      />
      <ul className="my-3 divide-y divide-line">
        {found.data?.items
          .filter((customer) => customer.is_active)
          .map((customer) => (
            <li key={customer.id}>
              <button
                type="button"
                className="flex w-full justify-between gap-3 px-2 py-3 text-left text-sm hover:bg-canvas"
                onClick={() => onPick(customer)}
              >
                <span>
                  <span className="block font-medium">{customer.name}</span>
                  <span className="text-muted">{customer.phone}</span>
                </span>
                {fixed(customer.balance) > 0n && (
                  <span className="text-warning">
                    Owes {formatMoney(customer.balance, settings.currency)}
                  </span>
                )}
              </button>
            </li>
          ))}
      </ul>
      {found.data?.items.length === 0 && (
        <p role="status" className="mb-3 text-sm text-muted">
          No customer found.
        </p>
      )}
      <div className="flex justify-between gap-2">
        <Button variant="secondary" onClick={() => onPick(null)}>
          No customer
        </Button>
        {can("customers.manage") && <Button onClick={() => setAdding(true)}>New customer</Button>}
      </div>
    </Dialog>
  );
}
