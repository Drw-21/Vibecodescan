"use client";

import { DataTable } from "@/components/ui/data-table";
import { Card } from "@/components/ui/layout";
import { useOrganization, useOrgGet, useOrgList } from "@/hooks/use-organization";
import { formatDateTime } from "@/lib/dates";

/** "sale.refunded" reads as "Sale refunded". */
export function describeAction(action: string): string {
  const text = action.replace(/[._]/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function AuditLog() {
  const { settings, can } = useOrganization();
  const list = useOrgList("/audit-log");
  const members = useOrgGet("/members", {}, { enabled: can("members.manage") });
  const names = new Map(members.data?.map((member) => [member.user_id, member.full_name]));
  return (
    <Card>
      <DataTable
        label="Activity log"
        rowKey={(row) => row.id}
        empty="Nothing recorded yet"
        {...list}
        columns={[
          { header: "When", cell: (row) => formatDateTime(row.created_at, settings.timezone) },
          { header: "Who", cell: (row) => (row.user_id && names.get(row.user_id)) || "System" },
          { header: "What", cell: (row) => describeAction(row.action) },
          {
            header: "Details",
            secondary: true,
            cell: (row) => (
              <span className="line-clamp-2 max-w-md text-muted">
                {Object.keys(row.details).length ? JSON.stringify(row.details) : "–"}
              </span>
            ),
          },
        ]}
      />
    </Card>
  );
}
