"use client";

import { Download } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { ErrorState, Loading } from "@/components/ui/feedback";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization } from "@/hooks/use-organization";
import { cn } from "@/lib/cn";
import { downloadCsv } from "@/lib/csv";
import { formatMoney } from "@/lib/money";

export interface StatementRow {
  name: string;
  /** Empty for a heading. */
  amount?: string;
  strong?: boolean;
}

/** A financial statement that can be printed or opened in a spreadsheet. */
export function Statement({
  title,
  file,
  rows,
  controls,
  error,
  retry,
  children,
}: {
  title: string;
  file: string;
  rows: StatementRow[] | undefined;
  controls: ReactNode;
  error: unknown;
  retry: () => void;
  children?: ReactNode;
}) {
  const { settings } = useOrganization();
  return (
    <Card className="max-w-3xl">
      <CardHeader title={title}>
        <div className="flex flex-wrap items-center gap-2">
          {controls}
          <Button
            variant="secondary"
            size="icon"
            aria-label="Download as a spreadsheet"
            disabled={!rows}
            onClick={() =>
              downloadCsv(`${file}.csv`, [
                [title, settings.currency],
                ...(rows ?? []).map((row) => [row.name, row.amount]),
              ])
            }
          >
            <Download className="size-4" aria-hidden />
          </Button>
        </div>
      </CardHeader>
      {error && !rows ? (
        <ErrorState error={error} retry={retry} />
      ) : !rows ? (
        <Loading />
      ) : (
        <table aria-label={title} className="w-full text-sm">
          <tbody>
            {rows.map((row, index) => (
              <Fragment key={index}>
                {row.amount === undefined ? (
                  <tr>
                    <th
                      colSpan={2}
                      scope="colgroup"
                      className="px-5 pt-5 pb-1 text-left font-semibold"
                    >
                      {row.name}
                    </th>
                  </tr>
                ) : (
                  <tr className={cn(row.strong && "border-t border-line-strong font-semibold")}>
                    <th
                      scope="row"
                      className={cn("px-5 py-2 text-left", !row.strong && "font-normal")}
                    >
                      {row.name}
                    </th>
                    <td className="px-5 py-2 text-right whitespace-nowrap">
                      {formatMoney(row.amount, settings.currency)}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
      {children && <div className="border-t border-line p-5 text-sm text-muted">{children}</div>}
    </Card>
  );
}
