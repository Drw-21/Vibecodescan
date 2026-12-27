"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/feedback";
import { Checkbox } from "@/components/ui/field";
import { Card } from "@/components/ui/layout";
import { SearchBox } from "@/components/ui/search-box";
import { useOrganization, useOrgList } from "@/hooks/use-organization";
import { useSearch } from "@/hooks/use-search";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatMoney, formatNumber } from "@/lib/money";
import type { StockItem } from "./item-picker";
import { KIND_NAMES } from "./kinds";

export function StockLevels() {
  const { branch, settings, can } = useOrganization();
  const { text, setText, search } = useSearch();
  const [lowOnly, setLowOnly] = useState(false);
  const [history, setHistory] = useState<StockItem | null>(null);
  const list = useOrgList("/stock", {
    query: { branch_id: branch.id, search, low_only: lowOnly },
  });
  const seeCosts = can("costs.view");
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-4 border-b border-line p-4">
        <SearchBox label="Search stock" value={text} onText={setText} />
        <Checkbox
          label="Only low stock"
          checked={lowOnly}
          onChange={(event) => setLowOnly(event.target.checked)}
        />
      </div>
      <DataTable
        label="Stock"
        rowKey={(row) => row.id}
        empty={lowOnly ? "Nothing is running low" : "No stock to show"}
        {...list}
        columns={[
          {
            header: "Item",
            cell: (row) => (
              <Button
                variant="link"
                size="inline"
                className="text-left whitespace-normal"
                onClick={() => setHistory(row)}
              >
                {row.label}
              </Button>
            ),
          },
          {
            header: "In stock",
            align: "right",
            cell: (row) => (
              <>
                <span className="font-medium">{formatNumber(row.on_hand)}</span>{" "}
                <span className="text-muted">{row.unit}</span>
                {row.sellable !== row.on_hand && (
                  <p className="text-warning">{formatNumber(row.sellable)} can be sold</p>
                )}
              </>
            ),
          },
          {
            header: "Status",
            cell: (row) =>
              fixed(row.sellable) <= 0n ? (
                <Badge tone="danger">Out of stock</Badge>
              ) : row.is_low ? (
                <Badge tone="warning">Low</Badge>
              ) : (
                <Badge tone="good">In stock</Badge>
              ),
          },
          ...(seeCosts
            ? [
                {
                  header: "Average cost",
                  align: "right" as const,
                  secondary: true,
                  cell: (row: StockItem) => formatMoney(row.average_cost, settings.currency),
                },
                {
                  header: "Value",
                  align: "right" as const,
                  secondary: true,
                  cell: (row: StockItem) => formatMoney(row.value, settings.currency),
                },
              ]
            : []),
        ]}
      />
      {history && <History item={history} onClose={() => setHistory(null)} />}
    </Card>
  );
}

function History({ item, onClose }: { item: StockItem; onClose: () => void }) {
  const { branch, settings } = useOrganization();
  const list = useOrgList("/stock/movements", {
    query: { branch_id: branch.id, variant_id: item.id, limit: 25 },
  });
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(open) => !open && onClose()}
      title={item.label}
      description="Everything that changed this stock, newest first."
    >
      <DataTable
        label="Stock history"
        rowKey={(row) => row.id}
        empty="No changes yet"
        {...list}
        columns={[
          { header: "When", cell: (row) => formatDateTime(row.occurred_at, settings.timezone) },
          { header: "What", cell: (row) => KIND_NAMES[row.kind] ?? row.kind },
          {
            header: "Change",
            align: "right",
            cell: (row) => `${fixed(row.quantity) > 0n ? "+" : ""}${formatNumber(row.quantity)}`,
          },
        ]}
      />
    </Dialog>
  );
}
