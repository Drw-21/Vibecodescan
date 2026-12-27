"use client";

import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { formatMoney, formatNumber, formatPercent } from "@/lib/money";
import { Loaded } from "./query-state";

type Report = OrgResult<"get", "/insights/trends">;
type Row = Report["business"][number];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function Direction({ row }: { row: Row }) {
  const [Icon, word] = {
    rising: [ArrowUpRight, "Rising"] as const,
    falling: [ArrowDownRight, "Falling"] as const,
    steady: [ArrowRight, "No clear trend"] as const,
  }[row.direction] ?? [ArrowRight, row.direction];
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon className="size-4" aria-hidden />
      {word}
      {row.direction !== "steady" && row.change !== null && ` ${formatPercent(row.change, 0)}`}
    </span>
  );
}

export function Trends({ branchId }: { branchId?: string }) {
  const { settings } = useOrganization();
  const report = useOrgGet("/insights/trends", { query: { branch_id: branchId } });
  return (
    <Loaded query={report}>
      {(data) => (
        <div className="space-y-5">
          {data.reason ? (
            <Notice title="Too early for trends">{data.reason}</Notice>
          ) : (
            <>
              <p className="max-w-3xl text-sm text-muted">
                {data.weeks} full weeks from {formatDate(data.first_week)}. A trend is shown only if
                it is unlikely to be chance and is at least 15%.
              </p>
              <Card>
                <CardHeader title="The business" />
                <DataTable
                  label="Business trends"
                  rows={data.business}
                  rowKey={(row) => row.label}
                  empty="No figures"
                  columns={[
                    { header: "Figure", cell: (row) => row.label },
                    { header: "Trend", cell: (row) => <Direction row={row} /> },
                    {
                      header: "Last full week",
                      align: "right",
                      cell: (row) => {
                        const last = row.weeks.at(-1) ?? "0";
                        return row.label === "Number of sales"
                          ? formatNumber(last)
                          : formatMoney(last, settings.currency);
                      },
                    },
                  ]}
                />
              </Card>
              <Card>
                <CardHeader title="Products with a clear trend">
                  <span className="text-sm text-muted">{data.products_checked} checked</span>
                </CardHeader>
                <DataTable
                  label="Products with a clear trend"
                  rows={data.products}
                  rowKey={(row) => row.variant_id ?? row.label}
                  empty="No product has a clear trend"
                  columns={[
                    { header: "Product", cell: (row) => row.label },
                    { header: "Trend", cell: (row) => <Direction row={row} /> },
                    {
                      header: "Last full week",
                      align: "right",
                      cell: (row) => `${formatNumber(row.weeks.at(-1) ?? "0")} ${row.unit ?? ""}`,
                    },
                  ]}
                />
              </Card>
              {data.emerging.length > 0 && (
                <Card>
                  <CardHeader title="New products gaining" />
                  <DataTable
                    label="New products gaining"
                    rows={data.emerging}
                    rowKey={(row) => row.variant_id}
                    empty="None"
                    columns={[
                      { header: "Product", cell: (row) => row.label },
                      {
                        header: "First sold",
                        secondary: true,
                        cell: (row) => formatDate(row.first_sold_on),
                      },
                      {
                        header: "Two weeks before",
                        align: "right",
                        cell: (row) => formatNumber(row.two_weeks_before),
                      },
                      {
                        header: "Last two weeks",
                        align: "right",
                        cell: (row) => `${formatNumber(row.last_two_weeks)} ${row.unit}`,
                      },
                    ]}
                  />
                  <p className="border-t border-line px-5 py-3 text-sm text-muted">
                    Too new to test, so this may still be chance.
                  </p>
                </Card>
              )}
            </>
          )}
          <BusyTimes data={data} currency={settings.currency} />
          <Card className="p-5 text-sm">
            <h2 className="font-semibold">Time of year</h2>
            {data.yearly_pattern ? (
              <p className="mt-2 text-muted">
                {data.yearly_pattern
                  .map((share, month) => `${MONTHS[month]} ${formatPercent(share)}`)
                  .join(", ")}{" "}
                of a year&apos;s sales.
              </p>
            ) : (
              <p className="mt-2 text-muted">
                Needs two full years of sales, so that one good month is not mistaken for a season.
              </p>
            )}
          </Card>
        </div>
      )}
    </Loaded>
  );
}

/** One colour from light to dark, with the figure in every cell. */
function BusyTimes({ data, currency }: { data: Report; currency: string }) {
  if (data.slots.length === 0) return null;
  const found = new Map(data.slots.map((slot) => [`${slot.weekday}-${slot.hour}`, slot]));
  const all = data.slots.map((slot) => slot.hour);
  const first = Math.min(...all);
  const hours = Array.from({ length: Math.max(...all) - first + 1 }, (_, index) => first + index);
  const largest = Math.max(...data.slots.map((slot) => Number(slot.sales)), 1);
  const short = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
  return (
    <Card>
      <CardHeader title="Busy times">
        <span className="text-sm text-muted">Sales in {currency}, last 12 weeks</span>
      </CardHeader>
      <div className="overflow-x-auto p-4" tabIndex={0} role="region" aria-label="Busy times">
        <table className="w-full border-separate border-spacing-0.5 text-center text-xs tabular-nums">
          <thead>
            <tr>
              <th scope="col" className="text-left font-medium text-muted">
                Day
              </th>
              {hours.map((hour) => (
                <th key={hour} scope="col" className="font-medium text-muted">
                  {hour}:00
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DAYS.map((day, index) => (
              <tr key={day}>
                <th scope="row" className="pr-3 text-left font-medium">
                  {day}
                </th>
                {hours.map((hour) => {
                  const slot = found.get(`${index + 1}-${hour}`);
                  const share = slot ? Math.max(Number(slot.sales) / largest, 0) : 0;
                  return (
                    <td
                      key={hour}
                      className="min-w-12 rounded-sm px-1 py-2"
                      style={{
                        // At most 45%, so dark text stays easy to read.
                        background: `color-mix(in srgb, var(--color-series-1) ${Math.round(share * 45)}%, var(--color-canvas))`,
                      }}
                    >
                      {slot ? short.format(Number(slot.sales)) : "–"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.weekly_pattern !== null && (
        <p className="border-t border-line px-5 py-3 text-sm text-muted">
          {data.weekly_pattern
            ? "Some weekdays are reliably busier than others."
            : "The differences between weekdays may be chance."}
        </p>
      )}
    </Card>
  );
}
