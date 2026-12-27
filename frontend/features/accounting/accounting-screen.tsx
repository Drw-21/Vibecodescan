"use client";

import { PageHeader } from "@/components/ui/layout";
import { Tabs } from "@/components/ui/tabs";
import { ChartOfAccounts } from "./chart-of-accounts";
import { Journal } from "./journal";
import { BalanceSheet, CashFlow, ProfitAndLoss, TaxReport } from "./statements";

export function AccountingScreen() {
  return (
    <>
      <PageHeader
        title="Accounts"
        description="Written automatically from sales, purchases, stock and expenses. Ask an accountant to check them before you file taxes."
      />
      <Tabs
        label="Accounts"
        items={[
          { id: "profit", label: "Profit and loss", content: <ProfitAndLoss /> },
          { id: "balance", label: "Balance sheet", content: <BalanceSheet /> },
          { id: "cash", label: "Cash flow", content: <CashFlow /> },
          { id: "tax", label: "Tax", content: <TaxReport /> },
          { id: "journal", label: "Journal", content: <Journal /> },
          { id: "accounts", label: "List of accounts", content: <ChartOfAccounts /> },
        ]}
      />
    </>
  );
}
