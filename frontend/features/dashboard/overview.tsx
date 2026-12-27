"use client";

import { Clock } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Bars } from "@/components/ui/bars";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Loading } from "@/components/ui/feedback";
import { controlClass } from "@/components/ui/field";
import { Card, CardHeader, PageHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { METHOD_NAMES } from "@/features/till/methods";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatDateTime } from "@/lib/dates";
import { fixed, formatMoney, formatNumber, formatPercent, sum } from "@/lib/money";

type Dashboard = OrgResult<"get", "/reports/dashboard">;

// The chart library is large, so it loads only for people who see the chart.
const TrendChart = dynamic(() => import("./trend-chart").then((module) => module.TrendChart), {
  ssr: false,
  loading: () => <Loading label="Loading the chart" />,
});

export function Overview() {
  const { settings, branch, can } = useOrganization();
  return (
    <>
      {can("reports.view") ? (
        <Figures />
      ) : (
        <>
          <PageHeader title={settings.name} description={`Working at ${branch.name}`} />
          <Shortcuts />
        </>
      )}
      <WorkingTime />
    </>
  );
}

function Shortcuts() {
  const { id, can } = useOrganization();
  const items = [
    { label: "Open the till", path: "till", needs: "sales.create" },
    { label: "Look at stock", path: "stock", needs: "stock.view" },
    { label: "Receive goods", path: "purchasing", needs: "purchasing.receive" },
  ].filter((item) => can(item.needs));
  return (
    <div className="flex flex-wrap gap-3">
      {items.map((item) => (
        <Button key={item.path} asChild variant="secondary">
          <Link href={`/o/${id}/${item.path}`}>{item.label}</Link>
        </Button>
      ))}
    </div>
  );
}

/** Start and end work, for people with a staff record in a business that uses attendance. */
function WorkingTime() {
  const { settings, branch } = useOrganization();
  const notify = useToast();
  const mine = useOrgGet("/me/attendance", {}, { enabled: settings.attendance_enabled });
  const start = useOrgWrite("post", "/me/attendance/start");
  const stop = useOrgWrite("post", "/me/attendance/stop");
  if (!settings.attendance_enabled || !mine.data?.is_available) return null;
  const { current } = mine.data;
  const onError = (error: Error) => notify(error.message, "error");
  return (
    <Card className="mt-5 flex flex-wrap items-center gap-4 p-5">
      <Clock className="size-5 text-muted" aria-hidden />
      <p className="flex-1 text-sm">
        {current
          ? `You started work ${formatDateTime(current.started_at, settings.timezone)}.`
          : "You have not started work."}
      </p>
      {current ? (
        <Button
          variant="secondary"
          busy={stop.isPending}
          onClick={() => stop.mutate({}, { onError })}
        >
          End work
        </Button>
      ) : (
        <Button
          busy={start.isPending}
          onClick={() => start.mutate({ body: { branch_id: branch.id } }, { onError })}
        >
          Start work
        </Button>
      )}
    </Card>
  );
}

function Figures() {
  const { settings, branches, branch, access } = useOrganization();
  const everything = access.all_branches;
  const [branchId, setBranchId] = useState(everything ? "" : branch.id);
  const period = usePeriod("today");
  const report = useOrgGet(
    "/reports/dashboard",
    { query: { ...period.dates, branch_id: branchId || undefined } },
    { enabled: period.isValid, placeholderData: (previous) => previous, refetchInterval: 60_000 },
  );
  return (
    <>
      <PageHeader
        title={settings.name}
        actions={
          <>
            {branches.length > 1 && (
              <select
                aria-label="Branches shown"
                className={cn(controlClass, "w-auto")}
                value={branchId}
                onChange={(event) => setBranchId(event.target.value)}
              >
                <option value="">{everything ? "All branches" : "All my branches"}</option>
                {branches.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            )}
            <PeriodPicker {...period.props} />
          </>
        }
      />
      {report.error && !report.data ? (
        <ErrorState error={report.error} retry={() => void report.refetch()} />
      ) : report.data ? (
        <Report report={report.data} />
      ) : (
        <Loading />
      )}
    </>
  );
}

function Report({ report }: { report: Dashboard }) {
  const { settings, id } = useOrganization();
  const money = (value: string | null) => formatMoney(value, settings.currency);
  const { figures, previous, now } = report;
  const compare = (current: string | null, before: string | null) =>
    current === null || before === null ? undefined : (
      <Change current={current} before={before} report={report} />
    );
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile label="Sales" value={money(figures.sales)}>
          {compare(figures.sales, previous.sales)}
        </Tile>
        <Tile label="Gross profit" value={money(figures.gross_profit)}>
          {figures.gross_margin === null
            ? undefined
            : `${formatPercent(figures.gross_margin)} of sales`}
        </Tile>
        {figures.net_profit === null ? (
          <Tile label="Average sale" value={money(figures.average_sale)} />
        ) : (
          <Tile label="Profit after expenses" value={money(figures.net_profit)}>
            {`Expenses ${money(figures.expenses)}`}
          </Tile>
        )}
        <Tile label="Number of sales" value={formatNumber(String(figures.sale_count))}>
          {figures.average_sale === null ? undefined : `Average ${money(figures.average_sale)}`}
        </Tile>
      </div>
      <TrendChart trend={report.trend} step={report.trend_step} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Best sellers" />
          {report.top_products.length === 0 ? (
            <EmptyState title="No sales in this period" />
          ) : (
            <Bars
              label="Best sellers"
              rows={report.top_products.map((row) => ({
                id: row.variant_id,
                label: row.label,
                size: Number(row.sales),
                value: money(row.sales),
                detail: `${formatNumber(row.quantity)} ${row.unit}`,
              }))}
            />
          )}
        </Card>
        <div className="space-y-5">
          <Card>
            <CardHeader title="How customers paid" />
            {report.payment_methods.length === 0 ? (
              <EmptyState title="No payments in this period" />
            ) : (
              <Bars
                label="How customers paid"
                rows={report.payment_methods.map((row) => ({
                  id: row.method,
                  label: METHOD_NAMES[row.method as keyof typeof METHOD_NAMES] ?? row.method,
                  size: Number(row.amount),
                  value: money(row.amount),
                }))}
              />
            )}
          </Card>
          {report.branches.length > 1 && (
            <Card>
              <CardHeader title="Branches" />
              <Bars
                label="Branches"
                rows={report.branches.map((row) => ({
                  id: row.branch_id,
                  label: row.name,
                  size: Number(row.sales),
                  value: money(row.sales),
                  detail: `profit ${money(row.gross_profit)}`,
                }))}
              />
            </Card>
          )}
        </div>
      </div>
      <h2 className="pt-2 font-semibold">Right now</h2>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        {now.cash && (
          <Tile
            label="Cash, bank and mobile money"
            value={formatMoney(sum(now.cash.map((row) => fixed(row.amount))), settings.currency)}
          >
            {now.cash.map((row) => (
              <span key={row.code} className="block">
                {row.name}: {money(row.amount)}
              </span>
            ))}
          </Tile>
        )}
        {now.owed_by_customers !== null && (
          <Tile label="Customers owe you" value={money(now.owed_by_customers)} />
        )}
        {now.owed_to_suppliers !== null && (
          <Tile label="You owe suppliers" value={money(now.owed_to_suppliers)} />
        )}
        <Tile label="Stock at cost" value={money(now.stock_value)} />
        <Tile
          label="Items to order"
          value={formatNumber(String(now.low_stock_items))}
          href={`/o/${id}/stock`}
        >
          At or below their reorder level
        </Tile>
        <Tile
          label="Stock expiring in 90 days"
          value={money(now.expiring_value)}
          href={`/o/${id}/stock?tab=expiry`}
        >
          {`${now.expiring_batches} batches. Already expired: ${now.expired_batches}, worth ${money(now.expired_value)}`}
        </Tile>
      </div>
    </div>
  );
}

function Change({
  current,
  before,
  report,
}: {
  current: string;
  before: string;
  report: Dashboard;
}) {
  const [now, then] = [Number(current), Number(before)];
  const period =
    report.previous_since === report.previous_until
      ? formatDate(report.previous_since)
      : `${formatDate(report.previous_since)} to ${formatDate(report.previous_until)}`;
  if (then <= 0) return <>No earlier sales to compare with</>;
  const change = (now - then) / then;
  const word = change > 0 ? "more" : "less";
  return (
    <>
      {change === 0 ? "The same as" : `${formatPercent(Math.abs(change), 0)} ${word} than`} {period}
    </>
  );
}

function Tile({
  label,
  value,
  href,
  children,
}: {
  label: string;
  value: string;
  href?: string;
  children?: ReactNode;
}) {
  return (
    <Card className="p-4">
      <h3 className="text-sm text-muted">
        {href ? (
          <Link href={href} className="underline underline-offset-4 hover:text-ink">
            {label}
          </Link>
        ) : (
          label
        )}
      </h3>
      <p className="mt-1 text-xl font-semibold tracking-tight sm:text-2xl">{value}</p>
      {children && <p className="mt-1 text-sm text-muted">{children}</p>}
    </Card>
  );
}
