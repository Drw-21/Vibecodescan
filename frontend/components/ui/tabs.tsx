"use client";

import { Tabs as Primitive } from "radix-ui";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";

export interface TabItem {
  id: string;
  label: string;
  content: ReactNode;
}

/** The open tab is kept in the address, so it survives a reload and can be shared. */
export function Tabs({ label, items }: { label: string; items: TabItem[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const wanted = search.get("tab");
  const value = items.find((item) => item.id === wanted)?.id ?? items[0]?.id;
  return (
    <Primitive.Root
      value={value}
      onValueChange={(id) => router.replace(`${pathname}?tab=${id}`, { scroll: false })}
    >
      <Primitive.List
        aria-label={label}
        className="mb-5 flex gap-1 overflow-x-auto border-b border-line"
      >
        {items.map((item) => (
          <Primitive.Trigger
            key={item.id}
            value={item.id}
            className="border-b-2 border-transparent px-3 py-2.5 text-sm whitespace-nowrap text-muted hover:text-ink data-[state=active]:border-brand data-[state=active]:font-semibold data-[state=active]:text-ink"
          >
            {item.label}
          </Primitive.Trigger>
        ))}
      </Primitive.List>
      {items.map((item) => (
        <Primitive.Content key={item.id} value={item.id}>
          {item.content}
        </Primitive.Content>
      ))}
    </Primitive.Root>
  );
}
