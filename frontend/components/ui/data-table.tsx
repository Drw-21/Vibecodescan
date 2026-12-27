"use client";

import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./button";
import { EmptyState, ErrorState, Loading } from "./feedback";

export interface Column<Row> {
  header: string;
  cell: (row: Row) => ReactNode;
  align?: "left" | "right";
  /** Hidden on small screens, where only the essentials fit. */
  secondary?: boolean;
}

interface DataTableProps<Row> {
  label: string;
  columns: Column<Row>[];
  rows: Row[] | undefined;
  rowKey: (row: Row) => string;
  error?: unknown;
  retry?: () => void;
  empty: string;
  emptyHint?: ReactNode;
  loadMore?: { hasMore: boolean; busy: boolean; load: () => void };
  footer?: ReactNode;
}

export function DataTable<Row>({
  label,
  columns,
  rows,
  rowKey,
  error,
  retry,
  empty,
  emptyHint,
  loadMore,
  footer,
}: DataTableProps<Row>) {
  if (error && !rows) return <ErrorState error={error} retry={retry} />;
  if (!rows) return <Loading label={`Loading ${label.toLowerCase()}`} />;
  if (rows.length === 0) return <EmptyState title={empty}>{emptyHint}</EmptyState>;
  const cellClass = (column: Column<Row>) =>
    cn(
      "px-4 py-3 first:pl-5 last:pr-5",
      column.align === "right" && "text-right",
      column.secondary && "hidden md:table-cell",
    );
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full text-sm" aria-label={label}>
          <thead>
            <tr className="border-b border-line text-left text-muted">
              {columns.map((column) => (
                <th
                  key={column.header}
                  scope="col"
                  className={cn(cellClass(column), "py-2.5 font-medium whitespace-nowrap")}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={rowKey(row)} className="border-b border-line last:border-0">
                {columns.map((column) => (
                  <td key={column.header} className={cellClass(column)}>
                    {column.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          {footer && <tfoot className="border-t border-line-strong font-semibold">{footer}</tfoot>}
        </table>
      </div>
      {loadMore?.hasMore && (
        <div className="border-t border-line p-3 text-center">
          <Button variant="ghost" size="sm" busy={loadMore.busy} onClick={loadMore.load}>
            Show more
          </Button>
        </div>
      )}
    </>
  );
}
