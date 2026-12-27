"use client";

import type { ComponentProps } from "react";
import { Select } from "@/components/ui/field";
import { useOrgGet } from "@/hooks/use-organization";

export function SupplierSelect(props: ComponentProps<"select">) {
  const suppliers = useOrgGet("/suppliers", { query: { limit: 200 } });
  return (
    <Select {...props}>
      <option value="">Choose a supplier</option>
      {suppliers.data?.items
        .filter((supplier) => supplier.is_active)
        .map((supplier) => (
          <option key={supplier.id} value={supplier.id}>
            {supplier.name}
          </option>
        ))}
    </Select>
  );
}
