"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { useOnceKey } from "@/hooks/use-once-key";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { downloadCsv } from "@/lib/csv";
import { COLUMNS, readImport, type ReadResult } from "./import-rows";

const ROWS_PER_REQUEST = 200;

export function ImportDialog({ onClose }: { onClose: () => void }) {
  const { branch } = useOrganization();
  const notify = useToast();
  const key = useOnceKey();
  const save = useOrgWrite("post", "/products/import");
  const [result, setResult] = useState<ReadResult | null>(null);
  const [saved, setSaved] = useState(0);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const start = async (rows: ReadResult["rows"]) => {
    setBusy(true);
    setFailure(null);
    try {
      for (let from = saved; from < rows.length; from += ROWS_PER_REQUEST) {
        const part = rows.slice(from, from + ROWS_PER_REQUEST);
        await save.mutateAsync({
          key: `${key}-${from}`,
          body: { branch_id: branch.id, rows: part },
        });
        setSaved(from + part.length);
      }
      notify(`${rows.length} products imported`);
      onClose();
    } catch (error) {
      setFailure((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const ready = result && result.problems.length === 0;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title="Import products"
      description={`Opening stock goes to ${branch.name}.`}
    >
      <div className="space-y-4">
        <p className="text-sm">
          Fill in the template in Excel or Google Sheets, save it as CSV, then choose it here. Only
          name and price are required.
        </p>
        <Button
          variant="secondary"
          size="sm"
          onClick={() =>
            downloadCsv("products-template.csv", [
              COLUMNS.map((column) => column.name),
              COLUMNS.map((column) => column.example),
            ])
          }
        >
          Download template
        </Button>
        <Field label="CSV file">
          <Input
            type="file"
            accept=".csv,text/csv"
            disabled={busy || saved > 0}
            className="h-auto py-2"
            onChange={async (event) => {
              const file = event.target.files?.[0];
              setFailure(null);
              setResult(file ? readImport(await file.text()) : null);
            }}
          />
        </Field>
        {result && result.problems.length > 0 && (
          <Notice tone="danger" title="Please correct the file and choose it again">
            <ul className="mt-1 list-disc pl-5">
              {result.problems.slice(0, 10).map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
            {result.problems.length > 10 && <p>And {result.problems.length - 10} more.</p>}
          </Notice>
        )}
        {failure && (
          <Notice tone="danger">
            {failure}
            {saved > 0 && ` The first ${saved} products were already saved.`}
          </Notice>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button disabled={!ready} busy={busy} onClick={() => ready && void start(result.rows)}>
            {ready ? `Import ${result.rows.length} products` : "Import"}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
