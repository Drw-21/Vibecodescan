"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox } from "@/components/ui/field";
import { Card, CardHeader } from "@/components/ui/layout";
import { PeriodPicker, usePeriod } from "@/features/reports/period";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";
import { downloadCsv } from "@/lib/csv";
import { formatDateTime } from "@/lib/dates";
import { formatNumber } from "@/lib/money";

/** Controlled medicines given out. It is written by sales and cannot be edited. */
export function Register() {
  const { branch, settings } = useOrganization();
  const period = usePeriod("month");
  const [everything, setEverything] = useState(false);
  const report = useOrgGet(
    "/pharmacy/register",
    { query: { ...period.dates, branch_id: branch.id, everything } },
    { enabled: period.isValid },
  );
  const when = (value: string) => formatDateTime(value, settings.timezone);
  const download = () =>
    downloadCsv(`register-${period.dates.since}-${period.dates.until}.csv`, [
      [
        "Date",
        "Medicine",
        "Quantity",
        "Unit",
        "Batch",
        "Rule",
        "Sale",
        "Prescription",
        "Patient",
        "Prescriber",
        "Pharmacist",
        "Missing",
      ],
      ...(report.data ?? []).map((row) => [
        when(row.occurred_at),
        row.label,
        row.quantity,
        row.unit,
        row.batch_numbers,
        row.class_name,
        row.sale_number,
        row.prescription_number,
        row.patient_name,
        row.prescriber_name,
        row.pharmacist,
        row.missing,
      ]),
    ]);
  return (
    <Card>
      <CardHeader title="Register">
        <div className="flex flex-wrap items-center gap-3">
          <Checkbox
            label="All restricted medicines"
            checked={everything}
            onChange={(event) => setEverything(event.target.checked)}
          />
          <PeriodPicker {...period.props} />
          <Button
            variant="secondary"
            size="icon"
            aria-label="Download as a spreadsheet"
            disabled={!report.data?.length}
            onClick={download}
          >
            <Download className="size-4" aria-hidden />
          </Button>
        </div>
      </CardHeader>
      <DataTable
        label="Register"
        rows={report.data}
        error={report.error}
        retry={() => void report.refetch()}
        rowKey={(row) => row.id}
        empty="Nothing in this period"
        columns={[
          {
            header: "Medicine",
            cell: (row) => (
              <>
                <p className="font-medium">{row.label}</p>
                <p className="text-muted">
                  {when(row.occurred_at)}
                  {row.batch_numbers && ` · batch ${row.batch_numbers}`}
                </p>
              </>
            ),
          },
          {
            header: "Quantity",
            align: "right",
            cell: (row) => `${formatNumber(row.quantity)} ${row.unit}`,
          },
          {
            header: "Prescription",
            cell: (row) =>
              row.prescription_number ? (
                <>
                  <p>{row.patient_name}</p>
                  <p className="text-muted">
                    {row.prescription_number}, {row.prescriber_name}
                  </p>
                </>
              ) : (
                "–"
              ),
          },
          {
            header: "Pharmacist",
            secondary: true,
            cell: (row) =>
              row.missing ? <Badge tone="danger">No {row.missing}</Badge> : (row.pharmacist ?? "–"),
          },
          { header: "Sale", secondary: true, cell: (row) => row.sale_number },
        ]}
      />
    </Card>
  );
}
