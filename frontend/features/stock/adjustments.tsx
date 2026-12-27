"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgList, useOrgWrite } from "@/hooks/use-organization";
import { formatDateTime } from "@/lib/dates";
import { fixed, formatNumber } from "@/lib/money";
import { AdjustmentDialog, type Mode } from "./adjustment-dialog";
import { KIND_NAMES } from "./kinds";

export const STATUS = {
  pending: <Badge tone="warning">Waiting for approval</Badge>,
  posted: <Badge tone="good">Done</Badge>,
  rejected: <Badge>Refused</Badge>,
} as Record<string, React.ReactNode>;

export function Adjustments() {
  const { can, settings, branches } = useOrganization();
  const notify = useToast();
  const [mode, setMode] = useState<Mode | null>(null);
  const list = useOrgList("/stock/adjustments");
  const decide = useOrgWrite("post", "/stock/adjustments/{adjustment_id}/decision");
  const answer = (id: string, approve: boolean) =>
    decide.mutate(
      { path: { adjustment_id: id }, body: { approve } },
      {
        onSuccess: () => notify(approve ? "Approved" : "Refused"),
        onError: (error) => notify(error.message, "error"),
      },
    );
  return (
    <Card>
      <CardHeader title="Changes and counts">
        {can("stock.adjust") && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => setMode("count")}>
              Count stock
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setMode("remove")}>
              Remove stock
            </Button>
            <Button size="sm" onClick={() => setMode("add")}>
              Add stock
            </Button>
          </div>
        )}
      </CardHeader>
      <DataTable
        label="Stock changes"
        rowKey={(row) => row.id}
        empty="No changes yet"
        emptyHint="Use “Add stock” for goods you already had before starting with this system."
        {...list}
        columns={[
          {
            header: "Change",
            cell: (row) => (
              <>
                <p className="font-medium">{KIND_NAMES[row.kind] ?? row.kind}</p>
                <p className="text-muted">
                  {row.number} · {branches.find((item) => item.id === row.branch_id)?.name}
                </p>
              </>
            ),
          },
          {
            header: "Items",
            cell: (row) => (
              <ul>
                {row.lines.slice(0, 3).map((line, index) => (
                  <li key={index}>
                    {line.label}
                    {line.batch_number && ` (${line.batch_number})`}:{" "}
                    {fixed(line.quantity) > 0n ? "+" : ""}
                    {formatNumber(line.quantity)}
                  </li>
                ))}
                {row.lines.length > 3 && (
                  <li className="text-muted">and {row.lines.length - 3} more</li>
                )}
              </ul>
            ),
          },
          { header: "Reason", secondary: true, cell: (row) => row.reason ?? "–" },
          {
            header: "When",
            secondary: true,
            cell: (row) => formatDateTime(row.created_at, settings.timezone),
          },
          {
            header: "Status",
            cell: (row) =>
              row.status === "pending" && can("stock.approve") ? (
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    disabled={decide.isPending}
                    onClick={() => answer(row.id, true)}
                  >
                    Approve
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={decide.isPending}
                    onClick={() => answer(row.id, false)}
                  >
                    Refuse
                  </Button>
                </div>
              ) : (
                STATUS[row.status]
              ),
          },
        ]}
      />
      {mode && <AdjustmentDialog mode={mode} onClose={() => setMode(null)} />}
    </Card>
  );
}
