"use client";

import { useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { useOrganization } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { formatMoney } from "@/lib/money";

type Day = OrgResult<"get", "/insights/forecasts">["forecasts"][number]["days"][number];
const tick = { fill: "var(--color-muted)", fontSize: 12 };

export function ForecastChart({ title, days }: { title: string; days: Day[] }) {
  const { settings } = useOrganization();
  const [asTable, setAsTable] = useState(false);
  const money = (value: string) => formatMoney(value, settings.currency);
  const short = new Intl.DateTimeFormat("en-UG", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  const points = days.map((day) => ({
    ...day,
    label: short.format(new Date(`${day.day}T00:00:00Z`)),
    height: Number(day.value),
    range: [Number(day.low), Number(day.high)],
  }));
  return (
    <div className="px-4 pb-4">
      <div className="flex items-center justify-end gap-4 text-sm">
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="h-0.5 w-4 rounded bg-series-1" /> Expected
        </span>
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="h-3 w-4 rounded-sm bg-series-1/15" /> Likely range of a day
        </span>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`${asTable ? "Show chart" : "Show table"}: ${title}`}
          onClick={() => setAsTable(!asTable)}
        >
          {asTable ? "Show chart" : "Show table"}
        </Button>
      </div>
      {asTable ? (
        <div className="max-h-80 overflow-y-auto">
          <DataTable
            label={title}
            rows={days}
            rowKey={(day) => day.day}
            empty="No figures"
            columns={[
              { header: "Day", cell: (day) => formatDate(day.day) },
              { header: "Expected", align: "right", cell: (day) => money(day.value) },
              { header: "Low", align: "right", cell: (day) => money(day.low) },
              { header: "High", align: "right", cell: (day) => money(day.high) },
            ]}
          />
        </div>
      ) : (
        <div
          className="h-64"
          role="img"
          aria-label={`Line chart: ${title}. Choose Show table to read the figures.`}
        >
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={points} margin={{ top: 8, right: 12 }} accessibilityLayer={false}>
              <CartesianGrid vertical={false} stroke="var(--color-line)" />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={{ stroke: "var(--color-line)" }}
                tick={tick}
                minTickGap={28}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                width={52}
                tick={tick}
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
                      <p>Expected: {money(point.value)}</p>
                      <p>
                        Likely: {money(point.low)} – {money(point.high)}
                      </p>
                    </div>
                  );
                }}
              />
              <Area
                dataKey="range"
                stroke="none"
                fill="var(--color-series-1)"
                fillOpacity={0.15}
                activeDot={false}
                isAnimationActive={false}
              />
              <Line
                dataKey="height"
                type="linear"
                stroke="var(--color-series-1)"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 5, stroke: "var(--color-surface)", strokeWidth: 2 }}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
