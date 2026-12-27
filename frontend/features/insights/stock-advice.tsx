"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { controlClass } from "@/components/ui/field";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import { downloadCsv } from "@/lib/csv";
import { formatDate } from "@/lib/dates";
import { fixed, formatMoney, formatNumber } from "@/lib/money";
import { Loaded, Stat } from "./query-state";

type Item = OrgResult<"get", "/insights/stock">["items"][number];

const RISKS: Record<string, React.ReactNode> = {
  out: <Badge tone="danger">Sold out</Badge>,
  high: <Badge tone="danger">Runs out before a delivery</Badge>,
  medium: <Badge tone="warning">Running low</Badge>,
  low: <Badge tone="good">Enough</Badge>,
  unknown: <Badge>Too new to say</Badge>,
};
const LEAD: Record<string, string> = {
  measured: "measured from past deliveries",
  promised: "from the supplier's record",
  assumed: "assumed, as nothing is recorded",
};
const above = (value: string) => fixed(value) > 0n;
const VIEWS = {
  order: { label: "To order now", test: (item: Item) => above(item.suggested_order) },
  low: { label: "Running out", test: (item: Item) => ["out", "high"].includes(item.risk) },
  dead: { label: "Not sold for 90 days", test: (item: Item) => item.movement === "dead" },
  excess: { label: "Too much stock", test: (item: Item) => above(item.excess_quantity) },
  expiry: { label: "Likely to expire unsold", test: (item: Item) => above(item.expiry_quantity) },
  all: { label: "Everything", test: () => true },
};

export function StockAdvice({ branchId }: { branchId: string }) {
  const { settings, branches } = useOrganization();
  const [view, setView] = useState<keyof typeof VIEWS>("order");
  const [cover, setCover] = useState("14");
  const report = useOrgGet(
    "/insights/stock",
    { query: { branch_id: branchId, cover_days: Number(cover) } },
    { placeholderData: (previous) => previous },
  );
  const money = (value: string) => formatMoney(value, settings.currency);
  const select = cn(controlClass, "w-auto");
  return (
    <Loaded query={report}>
      {(data) => {
        const rows = data.items.filter(VIEWS[view].test);
        return (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Stock at cost" value={money(data.stock_value)}>
                {data.turnover === null
                  ? "Needs 90 days of sales to show how fast it sells"
                  : `Sold ${formatNumber(data.turnover)} times over in a year`}
              </Stat>
              <Stat label="Not sold for 90 days" value={money(data.dead_value)} />
              <Stat label="More than half a year's need" value={money(data.excess_value)} />
              <Stat label="Likely to expire unsold" value={money(data.expiry_value)} />
            </div>
            <Card>
              <CardHeader
                title={`${branches.find((item) => item.id === branchId)?.name ?? "Stock"}`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Items shown"
                    className={select}
                    value={view}
                    onChange={(event) => setView(event.target.value as keyof typeof VIEWS)}
                  >
                    {Object.entries(VIEWS).map(([key, item]) => (
                      <option key={key} value={key}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Order enough for"
                    className={select}
                    value={cover}
                    onChange={(event) => setCover(event.target.value)}
                  >
                    {["7", "14", "30", "60"].map((days) => (
                      <option key={days} value={days}>
                        Enough for {days} days
                      </option>
                    ))}
                  </select>
                  <Button
                    variant="secondary"
                    size="icon"
                    aria-label="Download as a spreadsheet"
                    disabled={rows.length === 0}
                    onClick={() =>
                      downloadCsv("stock-advice.csv", [
                        [
                          "Item",
                          "Unit",
                          "Can be sold",
                          "On order",
                          "Sold a day",
                          "Days left",
                          "Suggested order",
                          "Supplier",
                          "Last sold",
                        ],
                        ...rows.map((row) => [
                          row.label,
                          row.unit,
                          row.sellable,
                          row.on_order,
                          row.daily_demand,
                          row.days_left,
                          row.suggested_order,
                          row.supplier_name,
                          row.last_sold_on,
                        ]),
                      ])
                    }
                  >
                    <Download className="size-4" aria-hidden />
                  </Button>
                </div>
              </CardHeader>
              <DataTable
                label="Stock advice"
                rows={rows}
                rowKey={(row) => row.variant_id}
                empty={view === "order" ? "Nothing to order now" : "Nothing here"}
                columns={[
                  {
                    header: "Item",
                    cell: (row) => (
                      <>
                        <p className="font-medium">{row.label}</p>
                        <p className="text-muted">
                          {row.last_sold_on
                            ? `Last sold ${formatDate(row.last_sold_on)}`
                            : "Never sold"}
                        </p>
                      </>
                    ),
                  },
                  {
                    header: "Can be sold",
                    align: "right",
                    cell: (row) => (
                      <>
                        <p>
                          {formatNumber(row.sellable)} {row.unit}
                        </p>
                        {above(row.on_order) && (
                          <p className="text-muted">{formatNumber(row.on_order)} on order</p>
                        )}
                      </>
                    ),
                  },
                  {
                    header: "Sold a day",
                    align: "right",
                    secondary: true,
                    cell: (row) =>
                      row.daily_demand === null ? (
                        "–"
                      ) : (
                        <>
                          <p>{Number(row.daily_demand).toFixed(1)}</p>
                          <p className="text-muted">{row.basis}</p>
                        </>
                      ),
                  },
                  {
                    header: "Lasts",
                    cell: (row) => (
                      <>
                        {RISKS[row.risk]}
                        {row.days_left !== null && (
                          <p className="text-muted">
                            {Math.floor(Number(row.days_left))} days, delivery takes{" "}
                            <span title={LEAD[row.lead_basis]}>
                              {formatNumber(row.lead_days)}
                              {row.lead_basis === "assumed" && " (assumed)"}
                            </span>
                          </p>
                        )}
                      </>
                    ),
                  },
                  {
                    header:
                      view === "expiry" ? "May expire" : view === "excess" ? "Too much" : "Order",
                    align: "right",
                    cell: (row) => {
                      const [amount, value] =
                        view === "expiry"
                          ? [row.expiry_quantity, row.expiry_value]
                          : view === "excess" || view === "dead"
                            ? [row.excess_quantity, row.excess_value]
                            : [row.suggested_order, null];
                      return (
                        <>
                          <p className="font-medium">
                            {above(amount) ? `${formatNumber(amount)} ${row.unit}` : "–"}
                          </p>
                          <p className="text-muted">
                            {value ? money(value) : above(amount) && row.supplier_name}
                          </p>
                        </>
                      );
                    },
                  },
                ]}
              />
              <p className="border-t border-line px-5 py-3 text-sm text-muted">
                Suggestions only. Nothing is ordered until you place an order under Purchasing.
              </p>
            </Card>
          </div>
        );
      }}
    </Loaded>
  );
}
