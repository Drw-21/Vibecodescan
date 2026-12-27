"use client";

import { FileUp, Plus } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Select } from "@/components/ui/field";
import { Card, PageHeader } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOrganization, useOrgGet, useOrgList } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import type { OrgResult } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { ImportDialog } from "./import-dialog";
import { ProductDialog } from "./product-dialog";
import { ProductEditor } from "./product-editor";

export type Product = OrgResult<"get", "/products">["items"][number];

export function ProductsScreen() {
  const { can, settings } = useOrganization();
  const { text, setText, search } = useSearch();
  const [categoryId, setCategoryId] = useState("");
  const [inactive, setInactive] = useState(false);
  const [open, setOpen] = useState<"new" | "import" | Product | null>(null);
  const categories = useOrgGet("/categories");
  const list = useOrgList("/products", {
    query: { search, category_id: categoryId || undefined, include_inactive: inactive },
  });
  const manage = can("products.manage");
  return (
    <>
      <PageHeader
        title="Products"
        actions={
          manage && (
            <>
              <Button variant="secondary" onClick={() => setOpen("import")}>
                <FileUp className="size-4" aria-hidden /> Import
              </Button>
              <Button onClick={() => setOpen("new")}>
                <Plus className="size-4" aria-hidden /> Add product
              </Button>
            </>
          )
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
          <SearchBox label="Search name, code or barcode" value={text} onText={setText} />
          <Select
            aria-label="Category"
            className="w-auto"
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
          >
            <option value="">All categories</option>
            {categories.data?.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
          <Checkbox
            label="Show removed"
            checked={inactive}
            onChange={(event) => setInactive(event.target.checked)}
          />
        </div>
        <DataTable
          label="Products"
          rowKey={(row) => row.id}
          empty={search ? "Nothing matches your search" : "No products yet"}
          emptyHint={!search && manage && "Add one, or import your list from a spreadsheet."}
          {...list}
          columns={[
            {
              header: "Name",
              cell: (row) => (
                <>
                  {manage ? (
                    <Button
                      variant="link"
                      size="inline"
                      className="text-left whitespace-normal"
                      onClick={() => setOpen(row)}
                    >
                      {row.name}
                    </Button>
                  ) : (
                    <span className="font-medium">{row.name}</span>
                  )}
                  {row.brand && <p className="text-muted">{row.brand}</p>}
                </>
              ),
            },
            {
              header: "Category",
              secondary: true,
              cell: (row) =>
                categories.data?.find((item) => item.id === row.category_id)?.name ?? "–",
            },
            {
              header: "Price",
              cell: (row) => (
                <ul>
                  {row.variants.flatMap((variant) =>
                    variant.packs
                      .filter((pack) => pack.is_active)
                      .map((pack) => (
                        <li key={pack.id}>
                          {formatMoney(pack.price, settings.currency)}{" "}
                          <span className="text-muted">
                            {[variant.name, pack.name].filter(Boolean).join(" · ")}
                          </span>
                        </li>
                      )),
                  )}
                </ul>
              ),
            },
            {
              header: "Status",
              secondary: true,
              cell: (row) =>
                row.is_active ? <Badge tone="good">On sale</Badge> : <Badge>Removed</Badge>,
            },
          ]}
        />
      </Card>
      {open === "new" && <ProductDialog onClose={() => setOpen(null)} />}
      {open === "import" && <ImportDialog onClose={() => setOpen(null)} />}
      {open && typeof open === "object" && (
        <ProductEditor key={open.id} productId={open.id} onClose={() => setOpen(null)} />
      )}
    </>
  );
}
