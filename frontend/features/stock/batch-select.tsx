"use client";

import type { ComponentProps } from "react";
import { Select } from "@/components/ui/field";
import { useOrgGet } from "@/hooks/use-organization";
import { formatDate } from "@/lib/dates";
import { formatNumber } from "@/lib/money";

/** Chooses one of the batches of an item that are at a branch. */
export function BatchSelect({
  branchId,
  variantId,
  empty = "Choose a batch",
  ...props
}: ComponentProps<"select"> & { branchId: string; variantId: string; empty?: string }) {
  const batches = useOrgGet("/stock/batches", {
    query: { branch_id: branchId, variant_id: variantId },
  });
  return (
    <Select {...props}>
      <option value="">{empty}</option>
      {batches.data
        ?.filter((batch) => batch.id)
        .map((batch) => (
          <option key={batch.id} value={batch.id ?? ""}>
            {batch.number} · {formatNumber(batch.quantity)} · {formatDate(batch.expiry_date)}
            {batch.is_expired ? " · expired" : ""}
          </option>
        ))}
    </Select>
  );
}
