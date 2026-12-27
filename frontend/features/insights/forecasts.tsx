"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Loading, Notice } from "@/components/ui/feedback";
import { controlClass } from "@/components/ui/field";
import { Card, CardHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatDateTime } from "@/lib/dates";
import { formatMoney, formatPercent } from "@/lib/money";
import { Loaded, Stat } from "./query-state";

type Report = OrgResult<"get", "/insights/forecasts">;
type Forecast = Report["forecasts"][number];

const ForecastChart = dynamic(
  () => import("./forecast-chart").then((module) => module.ForecastChart),
  { ssr: false, loading: () => <Loading label="Loading the chart" /> },
);
const MODELS: Record<string, string> = {
  same_day_last_week: "the same day last week",
  four_week_average: "the average of the last four weeks",
  weekday_average: "the average of each weekday over four weeks",
  theta: "the theta method",
  smoothing: "exponential smoothing",
  ets: "an exponential smoothing model with weekly pattern",
};

export function Forecasts({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const notify = useToast();
  const [horizon, setHorizon] = useState(28);
  const report = useOrgGet(
    "/insights/forecasts",
    {},
    {
      refetchInterval: (query) => (query.state.data?.is_refreshing ? 5_000 : false),
    },
  );
  const refresh = useOrgWrite("post", "/insights/refresh");
  return (
    <Loaded query={report}>
      {(data) => {
        const shown = data.forecasts.filter(
          (item) => item.horizon === horizon && item.branch_id === (branchId ?? null),
        );
        return (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="Days ahead"
                className={cn(controlClass, "w-auto")}
                value={horizon}
                onChange={(event) => setHorizon(Number(event.target.value))}
              >
                <option value={7}>Next 7 days</option>
                <option value={28}>Next 28 days</option>
                <option value={84}>Next 12 weeks</option>
              </select>
              <Button
                variant="secondary"
                busy={refresh.isPending || data.is_refreshing}
                onClick={() =>
                  refresh.mutate({}, { onError: (error) => notify(error.message, "error") })
                }
              >
                Work out again
              </Button>
              <p className="text-sm text-muted">
                {data.refreshed_at
                  ? `Made ${formatDateTime(data.refreshed_at, settings.timezone)}`
                  : "Made every night"}
              </p>
            </div>
            {shown.length === 0 && (
              <Notice title="No forecast yet">
                {branchId && data.refreshed_at
                  ? "With sales at one branch only, see the forecast for all branches."
                  : "Forecasts are made every night, or when you choose Work out again."}
              </Notice>
            )}
            {["sales", "cash"].map((subject) => {
              const item = shown.find((row) => row.subject === subject);
              return item && <ForecastCard key={subject} item={item} record={data.record} />;
            })}
          </div>
        );
      }}
    </Loaded>
  );
}

function ForecastCard({ item, record }: { item: Forecast; record: Report["record"] }) {
  const { settings } = useOrganization();
  const money = (value: string | null) => formatMoney(value, settings.currency);
  const title = item.subject === "sales" ? "Expected sales" : "Expected change in cash";
  const past = record.find(
    (row) =>
      row.subject === item.subject &&
      row.branch_id === item.branch_id &&
      row.horizon === item.horizon,
  );
  return (
    <Card>
      <CardHeader title={title}>
        {past?.is_drifting && <Badge tone="danger">Recently unreliable</Badge>}
      </CardHeader>
      {item.reason ? (
        <div className="p-5">
          <Notice title="Not enough history to forecast">{item.reason}</Notice>
        </div>
      ) : (
        <>
          <div className="grid gap-3 p-5 sm:grid-cols-3">
            <Stat label={`Next ${item.horizon} days`} value={money(item.total)}>
              An estimate, not a promise
            </Stat>
            <Stat label="Likely between" value={`${money(item.low)} – ${money(item.high)}`}>
              About 4 times in 5
            </Stat>
            <Stat
              label="Usual miss on one day"
              value={item.error === null ? "–" : formatPercent(item.error, 0)}
            >
              {item.is_simple
                ? "No model did better than a simple average"
                : `${formatPercent(item.simple_error, 0)} for a simple method`}
            </Stat>
          </div>
          <ForecastChart title={title} days={item.days} />
          <p className="border-t border-line px-5 py-3 text-sm text-muted">
            Based on {MODELS[item.model ?? ""] ?? item.model}, with records from{" "}
            {formatDate(item.data_from)} to {formatDate(item.data_until)}, tested on {item.checks}{" "}
            past periods.
            {item.subject === "cash" &&
              " Counts everyday money in and out, not loans or other manual entries."}
            {past &&
              ` Of ${past.compared} earlier forecasts, ${formatPercent(past.inside_range, 0)} came out inside their range.`}{" "}
            Holidays and other yearly events are not foreseen.
          </p>
        </>
      )}
    </Card>
  );
}
