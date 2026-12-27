"use client";

import { SearchPicker } from "@/components/ui/search-picker";
import { useOrgGet } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import type { OrgResult } from "@/lib/api";
import { formatNumber } from "@/lib/money";

export type PackOption = OrgResult<"get", "/packs">[number];

/** Choose what is bought: a single item, or a box of them. */
export function PackPicker({ onPick }: { onPick: (pack: PackOption) => void }) {
  const typed = useSearch(150);
  const results = useOrgGet(
    "/packs",
    { query: { search: typed.search } },
    { enabled: typed.search !== "" },
  );
  return (
    <SearchPicker
      label="Find an item by name, code or barcode"
      typed={typed}
      items={results.data}
      hint={(pack) =>
        pack.units === "1.000" ? pack.unit : `${formatNumber(pack.units)} ${pack.unit}`
      }
      onPick={onPick}
    />
  );
}
