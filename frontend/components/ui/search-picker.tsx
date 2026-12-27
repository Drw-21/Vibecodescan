"use client";

import { useId, useState } from "react";
import { cn } from "@/lib/cn";
import { SearchBox } from "./search-box";

/** A search box with a list to choose from. Works with a keyboard and a barcode scanner. */
export function SearchPicker<Item extends { id: string; label: string }>({
  label,
  typed: { text, setText, search },
  items: found,
  hint,
  onPick,
}: {
  label: string;
  typed: { text: string; setText: (text: string) => void; search: string };
  items: Item[] | undefined;
  hint?: (item: Item) => string;
  onPick: (item: Item) => void;
}) {
  const listId = useId();
  const [active, setActive] = useState(0);
  const items = search && text ? (found ?? []) : [];
  const pick = (item: Item | undefined) => {
    if (!item) return;
    onPick(item);
    setText("");
    setActive(0);
  };
  return (
    <div className="relative">
      <SearchBox
        label={label}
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
        className={cn(
          "absolute z-10 mt-1 w-full overflow-hidden rounded-control border border-line bg-surface shadow-lg",
          items.length === 0 && "hidden",
        )}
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
            {hint && <span className="whitespace-nowrap text-muted">{hint(item)}</span>}
          </li>
        ))}
      </ul>
      {search && text && found?.length === 0 && (
        <p role="status" className="mt-1 text-sm text-muted">
          Nothing matches “{search}”.
        </p>
      )}
    </div>
  );
}
