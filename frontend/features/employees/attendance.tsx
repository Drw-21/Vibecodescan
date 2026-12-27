"use client";

import { DataTable } from "@/components/ui/data-table";
import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Badge, Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDateTime, fromLocalInput, toLocalInput } from "@/lib/dates";

type Row = OrgResult<"get", "/attendance">[number];

function hours(row: Row): string {
  if (!row.ended_at) return "Working";
  const minutes = Math.round((Date.parse(row.ended_at) - Date.parse(row.started_at)) / 60_000);
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function Attendance() {
  const { settings, can } = useOrganization();
  const period = usePeriod("week");
  const report = useOrgGet(
    "/attendance",
    { query: period.dates },
    { enabled: period.isValid && settings.attendance_enabled },
  );
  const [correcting, setCorrecting] = useState<Row | null>(null);
  if (!settings.attendance_enabled) {
    return (
      <Notice title="Attendance is off">
        The owner can turn it on under Business and staff. People then start and end work from their
        Overview page.
      </Notice>
    );
  }
  return (
    <Card>
      <CardHeader title="Attendance">
        <PeriodPicker {...period.props} />
      </CardHeader>
      <DataTable
        label="Attendance"
        rows={report.data}
        error={report.error}
        retry={() => void report.refetch()}
        rowKey={(row) => row.id}
        empty="Nobody has recorded work in this period"
        columns={[
          { header: "Name", cell: (row) => row.employee_name },
          { header: "Started", cell: (row) => formatDateTime(row.started_at, settings.timezone) },
          {
            header: "Time worked",
            cell: (row) => (
              <>
                {hours(row)} {row.is_corrected && <Badge>Corrected</Badge>}
              </>
            ),
          },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              can("employees.manage") && (
                <Button size="sm" variant="ghost" onClick={() => setCorrecting(row)}>
                  Correct
                </Button>
              ),
          },
        ]}
      />
      {correcting && <CorrectDialog row={correcting} onClose={() => setCorrecting(null)} />}
    </Card>
  );
}

const schema = z.object({
  started_at: z.string().min(1, "Enter when work started"),
  ended_at: z.string(),
  reason: z.string().trim().min(3, "Give a reason").max(500, "Use at most 500 characters"),
});

function CorrectDialog({ row, onClose }: { row: Row; onClose: () => void }) {
  const { settings } = useOrganization();
  const correct = useOrgWrite("patch", "/attendance/{attendance_id}");
  const form = useZodForm(schema, {
    started_at: toLocalInput(row.started_at, settings.timezone),
    ended_at: row.ended_at ? toLocalInput(row.ended_at, settings.timezone) : "",
    reason: "",
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={`Correct the hours of ${row.employee_name}`}
      form={form}
      success="Hours corrected"
      onClose={onClose}
      onSubmit={({ started_at, ended_at, reason }) =>
        correct.mutateAsync({
          path: { attendance_id: row.id },
          body: {
            started_at: fromLocalInput(started_at, settings.timezone),
            ended_at: ended_at ? fromLocalInput(ended_at, settings.timezone) : null,
            reason,
          },
        })
      }
    >
      <Field label="Started" error={errors.started_at?.message}>
        <Input type="datetime-local" {...form.register("started_at")} />
      </Field>
      <Field label="Ended" hint="Leave empty if still working" error={errors.ended_at?.message}>
        <Input type="datetime-local" {...form.register("ended_at")} />
      </Field>
      <Field label="Reason" error={errors.reason?.message}>
        <Input {...form.register("reason")} />
      </Field>
    </FormDialog>
  );
}
