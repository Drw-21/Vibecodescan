import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";

export type Restriction = OrgResult<"get", "/pharmacy/restrictions">[number];

/** Items that need a prescription or a pharmacist, by item. Empty for other businesses. */
export function useRestrictions(): Map<string, Restriction> {
  const { settings } = useOrganization();
  const list = useOrgGet(
    "/pharmacy/restrictions",
    {},
    { enabled: settings.pharmacy_enabled, staleTime: 60_000 },
  );
  return new Map(list.data?.map((row) => [row.variant_id, row]));
}
