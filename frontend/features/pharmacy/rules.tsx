"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Notice } from "@/components/ui/feedback";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { requiredText } from "@/lib/validation";

type Rule = OrgResult<"get", "/pharmacy/classes">[number];
const yes = (value: boolean) => (value ? "Yes" : "No");

export function Rules() {
  const rules = useOrgGet("/pharmacy/classes");
  const [editing, setEditing] = useState<Rule | "new" | null>(null);
  return (
    <div className="space-y-4">
      <Notice tone="warning" title="Check these with your pharmacist and regulator">
        These are starting points, not legal advice. Change them to match the law where you work.
      </Notice>
      <Card>
        <CardHeader title="Selling rules">
          <Button size="sm" onClick={() => setEditing("new")}>
            Add rule
          </Button>
        </CardHeader>
        <DataTable
          label="Selling rules"
          rows={rules.data}
          error={rules.error}
          retry={() => void rules.refetch()}
          rowKey={(row) => row.id}
          empty="No rules yet"
          columns={[
            { header: "Name", cell: (row) => <span className="font-medium">{row.name}</span> },
            { header: "Prescription", cell: (row) => yes(row.needs_prescription) },
            { header: "Pharmacist", cell: (row) => yes(row.needs_pharmacist) },
            { header: "In the register", secondary: true, cell: (row) => yes(row.in_register) },
            {
              header: "Actions",
              align: "right",
              cell: (row) => (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Edit ${row.name}`}
                  onClick={() => setEditing(row)}
                >
                  Edit
                </Button>
              ),
            },
          ]}
        />
      </Card>
      {editing && (
        <RuleDialog
          rule={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

const schema = z.object({
  name: requiredText("Enter a name", 100),
  needs_prescription: z.boolean(),
  needs_pharmacist: z.boolean(),
  in_register: z.boolean(),
});

function RuleDialog({ rule, onClose }: { rule?: Rule; onClose: () => void }) {
  const create = useOrgWrite("post", "/pharmacy/classes");
  const update = useOrgWrite("put", "/pharmacy/classes/{class_id}");
  const form = useZodForm(schema, {
    name: rule?.name ?? "",
    needs_prescription: rule?.needs_prescription ?? false,
    needs_pharmacist: rule?.needs_pharmacist ?? false,
    in_register: rule?.in_register ?? false,
  });
  return (
    <FormDialog
      title={rule ? `Edit ${rule.name}` : "New rule"}
      form={form}
      success="Rule saved"
      onClose={onClose}
      onSubmit={(body) =>
        rule
          ? update.mutateAsync({ path: { class_id: rule.id }, body })
          : create.mutateAsync({ body })
      }
    >
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input autoFocus {...form.register("name")} />
      </Field>
      <Checkbox label="Needs a recorded prescription" {...form.register("needs_prescription")} />
      <Checkbox
        label="Needs a pharmacist's approval"
        hint="The pharmacist types their PIN at the till."
        {...form.register("needs_pharmacist")}
      />
      <Checkbox label="Written in the register" {...form.register("in_register")} />
    </FormDialog>
  );
}
