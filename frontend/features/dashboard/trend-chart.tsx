"use client";

import { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatMoney } from "@/lib/money";

type Dashboard = OrgResult<"get", "/reports/dashboard">;

const LABELS: Record<string, Intl.DateTimeFormatOptions> = {
  hour: { hour: "numeric", minute: "2-digit" },
  day: { day: "numeric", month: "short" },
  month: { month: "short", year: "numeric" },
};
const SERIES = [
  { key: "sales", name: "Sales", color: "var(--color-series-1)" },
  { key: "profit", name: "Gross profit", color: "var(--color-series-2)" },
] as const;

export function TrendChart({ trend, step }: { trend: Dashboard["trend"]; step: string }) {
  const { settings } = useOrganization();
  const [asTable, setAsTable] = useState(false);
  const format = new Intl.DateTimeFormat("en-UG", { ...LABELS[step], timeZone: settings.timezone });
  // Drawing needs ordinary numbers. The exact figures are shown in the tooltip and the table.
  const points = trend.map((point) => ({
    ...point,
    label: format.format(new Date(point.start)),
    salesHeight: Number(point.sales),
    profitHeight: Number(point.gross_profit),
  }));
  return (
    <Card>
      <CardHeader title="Sales and gross profit">
        <div className="flex items-center gap-4 text-sm">
          {SERIES.map((series) => (
            <span key={series.key} className="flex items-center gap-1.5">
              <span
                aria-hidden
                className="h-0.5 w-4 rounded"
                style={{ background: series.color }}
              />
              {series.name}
            </span>
          ))}
          <Button size="sm" variant="ghost" onClick={() => setAsTable(!asTable)}>
            {asTable ? "Show chart" : "Show table"}
          </Button>
        </div>
      </CardHeader>
      {asTable ? (
        <div className="max-h-80 overflow-y-auto">
          <DataTable
            label="Sales and gross profit"
            rows={points}
            rowKey={(point) => point.start}
            empty="No figures"
            columns={[
              { header: "When", cell: (point) => point.label },
              {
                header: "Sales",
                align: "right",
                cell: (point) => formatMoney(point.sales, settings.currency),
              },
              {
                header: "Gross profit",
                align: "right",
                cell: (point) => formatMoney(point.gross_profit, settings.currency),
              },
              { header: "Number of sales", align: "right", cell: (point) => point.sale_count },
            ]}
          />
        </div>
      ) : (
        <div
          className="h-72 p-4"
          role="img"
          aria-label="Line chart of sales and gross profit. Choose Show table to read the figures."
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 8, right: 12 }} accessibilityLayer={false}>
              <CartesianGrid vertical={false} stroke="var(--color-line)" />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={{ stroke: "var(--color-line)" }}
                tick={{ fill: "var(--color-muted)", fontSize: 12 }}
                minTickGap={28}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                width={52}
                tick={{ fill: "var(--color-muted)", fontSize: 12 }}
                tickFormatter={(value: number) =>
                  new Intl.NumberFormat("en", { notation: "compact" }).format(value)
                }
              />
              <Tooltip
                isAnimationActive={false}
                cursor={{ stroke: "var(--color-line-strong)" }}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as (typeof points)[number] | undefined;
                  if (!active || !point) return null;
                  return (
                    <div className="rounded-control border border-line bg-surface px-3 py-2 text-sm shadow-lg">
                      <p className="mb-1 text-muted">{point.label}</p>
                      <p>Sales: {formatMoney(point.sales, settings.currency)}</p>
                      <p>Gross profit: {formatMoney(point.gross_profit, settings.currency)}</p>
                      <p>
                        {point.sale_count} {point.sale_count === 1 ? "sale" : "sales"}
                      </p>
                    </div>
                  );
                }}
              />
              {SERIES.map((series) => (
                <Line
                  key={series.key}
                  dataKey={`${series.key}Height`}
                  name={series.name}
                  type="linear"
                  stroke={series.color}
                  strokeWidth={2}
                  dot={points.length === 1 ? { r: 4, fill: series.color } : false}
                  activeDot={{ r: 5, stroke: "var(--color-surface)", strokeWidth: 2 }}
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
