"use client";

import { useId, useState } from "react";
import { SearchBox } from "@/components/ui/search-box";
import { useOrgGet } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import type { OrgResult } from "@/lib/api";
import { formatNumber } from "@/lib/money";

export type StockItem = OrgResult<"get", "/stock">["items"][number];

/** Search for an item in stock and choose it. Works with a keyboard and a barcode scanner. */
export function ItemPicker({
  branchId,
  onPick,
}: {
  branchId: string;
  onPick: (item: StockItem) => void;
}) {
  const listId = useId();
  const { text, setText, search } = useSearch(150);
  const [active, setActive] = useState(0);
  const results = useOrgGet(
    "/stock",
    { query: { branch_id: branchId, search, limit: 8 } },
    { enabled: search !== "" },
  );
  const items = search && text ? (results.data?.items ?? []) : [];
  const pick = (item: StockItem | undefined) => {
    if (!item) return;
    onPick(item);
    setText("");
    setActive(0);
  };
  return (
    <div className="relative">
      <SearchBox
        label="Find an item by name, code or barcode"
        className="max-w-none"
        value={text}
        onText={(value) => {
          setText(value);
          setActive(0);
        }}
        role="combobox"
        aria-expanded={items.length > 0}
        aria-controls={listId}
        aria-activedescendant={items[active] ? `${listId}-${active}` : undefined}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const step = event.key === "ArrowDown" ? 1 : -1;
            setActive((active + step + items.length) % Math.max(1, items.length));
          } else if (event.key === "Enter") {
            event.preventDefault();
            if (search === text.trim()) pick(items[active]);
          }
        }}
      />
      <ul
        id={listId}
        role="listbox"
        aria-label="Matching items"
        className={
          items.length > 0
            ? "absolute z-10 mt-1 w-full overflow-hidden rounded-control border border-line bg-surface shadow-lg"
            : "hidden"
        }
      >
        {items.map((item, index) => (
          <li
            key={item.id}
            id={`${listId}-${index}`}
            role="option"
            aria-selected={index === active}
            className="flex cursor-pointer justify-between gap-3 px-3 py-2.5 text-sm aria-selected:bg-brand-soft"
            onMouseEnter={() => setActive(index)}
            onMouseDown={(event) => {
              event.preventDefault();
              pick(item);
            }}
          >
            <span>{item.label}</span>
            <span className="whitespace-nowrap text-muted">
              {formatNumber(item.on_hand)} {item.unit}
            </span>
          </li>
        ))}
      </ul>
      {search && text && results.data?.items.length === 0 && (
        <p role="status" className="mt-1 text-sm text-muted">
          Nothing matches “{search}”.
        </p>
      )}
    </div>
  );
}
