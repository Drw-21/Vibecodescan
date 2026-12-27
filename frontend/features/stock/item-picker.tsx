"use client";

import { SearchPicker } from "@/components/ui/search-picker";
import { useOrgGet } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import type { OrgResult } from "@/lib/api";
import { formatNumber } from "@/lib/money";

export type StockItem = OrgResult<"get", "/stock">["items"][number];

/** Search for an item in stock and choose it. */
export function ItemPicker({
  branchId,
  onPick,
}: {
  branchId: string;
  onPick: (item: StockItem) => void;
}) {
  const typed = useSearch(150);
  const results = useOrgGet(
    "/stock",
    { query: { branch_id: branchId, search: typed.search, limit: 8 } },
    { enabled: typed.search !== "" },
  );
  return (
    <SearchPicker
      label="Find an item by name, code or barcode"
      typed={typed}
      items={results.data?.items}
      hint={(item) => `${formatNumber(item.on_hand)} ${item.unit}`}
      onPick={onPick}
    />
  );
}
