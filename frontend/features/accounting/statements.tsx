"use client";

import { useState } from "react";
import { controlClass } from "@/components/ui/field";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { cn } from "@/lib/cn";
import { today } from "@/lib/dates";
import { formatPercent } from "@/lib/money";
import { Statement, type StatementRow } from "./statement";

type Named = { name: string; amount: string };
const section = (name: string, rows: Named[]): StatementRow[] =>
  rows.length === 0 ? [] : [{ name }, ...rows.map(({ name, amount }) => ({ name, amount }))];

export function ProfitAndLoss() {
  const { branches } = useOrganization();
  const period = usePeriod("month");
  const [branchId, setBranchId] = useState("");
  const report = useOrgGet(
    "/reports/profit-and-loss",
    { query: { ...period.dates, branch_id: branchId || undefined } },
    { enabled: period.isValid },
  );
  const data = report.data;
  return (
    <Statement
      title="Profit and loss"
      file={`profit-and-loss-${period.dates.since}-${period.dates.until}`}
      error={report.error}
      retry={() => void report.refetch()}
      controls={
        <>
          {branches.length > 1 && (
            <select
              aria-label="Branches shown"
              className={cn(controlClass, "w-auto")}
              value={branchId}
              onChange={(event) => setBranchId(event.target.value)}
            >
              <option value="">Whole business</option>
              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branch.name}
                </option>
              ))}
            </select>
          )}
          <PeriodPicker {...period.props} />
        </>
      }
      rows={
        data && [
          { name: "Sales, without tax", amount: data.total_sales, strong: true },
          ...section("Cost of what was sold", data.cost_of_sales),
          { name: "Gross profit", amount: data.gross_profit, strong: true },
          ...section("Other income", data.other_income),
          ...section("Expenses", data.expenses),
          { name: "Total expenses", amount: data.total_expenses, strong: true },
          { name: "Net profit", amount: data.net_profit, strong: true },
        ]
      }
    />
  );
}

export function BalanceSheet() {
  const { settings } = useOrganization();
  const [day, setDay] = useState(() => today(settings.timezone));
  const report = useOrgGet("/reports/balance-sheet", { query: { day } }, { enabled: day !== "" });
  const data = report.data;
  return (
    <Statement
      title="Balance sheet"
      file={`balance-sheet-${day}`}
      error={report.error}
      retry={() => void report.refetch()}
      controls={
        <input
          type="date"
          aria-label="On this day"
          className={cn(controlClass, "w-auto")}
          value={day}
          onChange={(event) => setDay(event.target.value)}
        />
      }
      rows={
        data && [
          ...section("What the business has", data.assets),
          { name: "Total assets", amount: data.total_assets, strong: true },
          ...section("What the business owes", data.liabilities),
          { name: "Total liabilities", amount: data.total_liabilities, strong: true },
          ...section("What belongs to the owner", data.equity),
          { name: "Total equity", amount: data.total_equity, strong: true },
        ]
      }
    >
      Total assets always equal total liabilities plus total equity.
    </Statement>
  );
}

export function CashFlow() {
  const period = usePeriod("month");
  const report = useOrgGet(
    "/reports/cash-flow",
    { query: period.dates },
    { enabled: period.isValid },
  );
  const data = report.data;
  return (
    <Statement
      title="Cash flow"
      file={`cash-flow-${period.dates.since}-${period.dates.until}`}
      error={report.error}
      retry={() => void report.refetch()}
      controls={<PeriodPicker {...period.props} />}
      rows={
        data && [
          { name: "Money at the start", amount: data.opening, strong: true },
          ...section("Everyday trading", data.operating),
          ...section("Equipment and other long-term things", data.investing),
          ...section("Owner and loans", data.financing),
          { name: "Change", amount: data.change, strong: true },
          { name: "Money at the end", amount: data.closing, strong: true },
        ]
      }
    >
      Counts cash, bank, mobile money and card payments on the way.
    </Statement>
  );
}

export function TaxReport() {
  const period = usePeriod("last_month");
  const report = useOrgGet("/reports/tax", { query: period.dates }, { enabled: period.isValid });
  const data = report.data;
  return (
    <Statement
      title="Tax"
      file={`tax-${period.dates.since}-${period.dates.until}`}
      error={report.error}
      retry={() => void report.refetch()}
      controls={<PeriodPicker {...period.props} />}
      rows={
        data && [
          ...section(
            "Sales without tax",
            data.sales.map((row) => ({
              name: `${row.name} (${formatPercent(row.rate, 0)})`,
              amount: row.net,
            })),
          ),
          { name: "Tax collected on sales", amount: data.collected, strong: true },
          { name: "Tax paid on purchases and expenses", amount: data.paid_on_purchases },
          { name: "Difference", amount: data.difference, strong: true },
        ]
      }
    >
      These are your own records, not a tax return, and nothing is sent to the tax authority. Your
      accountant decides which tax on purchases can be claimed.
    </Statement>
  );
}
