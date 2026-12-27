"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { optionalDate, optionalText, requiredText } from "@/lib/validation";

type Employee = OrgResult<"get", "/employees">[number];

export function Employees() {
  const { branches, can } = useOrganization();
  const employees = useOrgGet("/employees");
  const [editing, setEditing] = useState<Employee | "new" | null>(null);
  const branchName = (id: string) => branches.find((branch) => branch.id === id)?.name ?? "–";
  return (
    <Card>
      <CardHeader title="Employees">
        {can("employees.manage") && (
          <Button size="sm" onClick={() => setEditing("new")}>
            Add employee
          </Button>
        )}
      </CardHeader>
      <DataTable
        label="Employees"
        rows={employees.data}
        error={employees.error}
        retry={() => void employees.refetch()}
        rowKey={(row) => row.id}
        empty="No employees yet"
        emptyHint="Add everyone who works here, including people who never sign in."
        columns={[
          {
            header: "Name",
            cell: (row) => (
              <>
                <p className="font-medium">
                  {row.full_name} {row.ended_on && <Badge>Left</Badge>}
                </p>
                <p className="text-muted">{row.job_title}</p>
              </>
            ),
          },
          { header: "Phone", secondary: true, cell: (row) => row.phone ?? "–" },
          { header: "Branch", cell: (row) => branchName(row.branch_id) },
          { header: "Started", secondary: true, cell: (row) => formatDate(row.started_on) },
          {
            header: "Actions",
            align: "right",
            cell: (row) =>
              can("employees.manage") && (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Edit ${row.full_name}`}
                  onClick={() => setEditing(row)}
                >
                  Edit
                </Button>
              ),
          },
        ]}
      />
      {editing && (
        <EmployeeDialog
          employee={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </Card>
  );
}

const schema = z.object({
  full_name: requiredText("Enter a name"),
  job_title: optionalText(100),
  phone: optionalText(50),
  branch_id: z.string(),
  membership_id: z.string().transform((value) => value || null),
  started_on: optionalDate,
  ended_on: optionalDate,
  note: optionalText(1000),
});

function EmployeeDialog({ employee, onClose }: { employee?: Employee; onClose: () => void }) {
  const { branches, branch, can } = useOrganization();
  // Linking a sign-in account needs the list of accounts, which not everyone may see.
  const members = useOrgGet("/members", {}, { enabled: can("members.manage") });
  const create = useOrgWrite("post", "/employees");
  const update = useOrgWrite("put", "/employees/{employee_id}");
  const form = useZodForm(schema, {
    full_name: employee?.full_name ?? "",
    job_title: employee?.job_title ?? "",
    phone: employee?.phone ?? "",
    branch_id: employee?.branch_id ?? branch.id,
    membership_id: employee?.membership_id ?? "",
    started_on: employee?.started_on ?? "",
    ended_on: employee?.ended_on ?? "",
    note: employee?.note ?? "",
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={employee ? `Edit ${employee.full_name}` : "New employee"}
      form={form}
      success="Employee saved"
      onClose={onClose}
      onSubmit={(body) =>
        employee
          ? update.mutateAsync({ path: { employee_id: employee.id }, body })
          : create.mutateAsync({ body })
      }
    >
      <Field label="Full name" error={errors.full_name?.message}>
        <Input autoFocus {...form.register("full_name")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Job" optional error={errors.job_title?.message}>
          <Input {...form.register("job_title")} />
        </Field>
        <Field label="Phone" optional error={errors.phone?.message}>
          <Input type="tel" {...form.register("phone")} />
        </Field>
        <Field label="Branch">
          <Select {...form.register("branch_id")}>
            {branches.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
        {members.data && (
          <Field label="Sign-in account" optional hint="Needed to record their working hours.">
            <Select {...form.register("membership_id")}>
              <option value="">None</option>
              {members.data.map((member) => (
                <option key={member.id} value={member.id}>
                  {member.full_name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label="First day" optional error={errors.started_on?.message}>
          <Input type="date" {...form.register("started_on")} />
        </Field>
        <Field label="Last day" optional error={errors.ended_on?.message}>
          <Input type="date" {...form.register("ended_on")} />
        </Field>
      </div>
      <Field label="Note" optional error={errors.note?.message}>
        <Textarea {...form.register("note")} />
      </Field>
    </FormDialog>
  );
}
