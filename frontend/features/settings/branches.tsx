"use client";

import { Plus } from "lucide-react";
import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card, CardHeader } from "@/components/ui/layout";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { optionalText, requiredText } from "@/lib/validation";

type Branch = OrgResult<"get", "/branches">[number];
type Device = OrgResult<"get", "/devices">[number];
const code = z
  .string()
  .trim()
  .toUpperCase()
  .regex(/^[A-Z0-9]{2,8}$/, "Use 2 to 8 letters or numbers");

export function Branches() {
  const { can } = useOrganization();
  const branches = useOrgGet("/branches");
  const devices = useOrgGet("/devices", {}, { enabled: can("devices.manage") });
  const [branch, setBranch] = useState<Branch | "new" | null>(null);
  const [device, setDevice] = useState<Device | "new" | null>(null);
  const status = (active: boolean) =>
    active ? <Badge tone="good">Open</Badge> : <Badge>Closed</Badge>;
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Branches">
          {can("organization.manage") && (
            <Button size="sm" onClick={() => setBranch("new")}>
              <Plus className="size-4" aria-hidden /> Add branch
            </Button>
          )}
        </CardHeader>
        <DataTable
          label="Branches"
          rows={branches.data}
          rowKey={(row) => row.id}
          error={branches.error}
          retry={() => void branches.refetch()}
          empty="No branches yet"
          columns={[
            { header: "Name", cell: (row) => <span className="font-medium">{row.name}</span> },
            { header: "Code", cell: (row) => row.code },
            { header: "Phone", cell: (row) => row.phone ?? "–", secondary: true },
            { header: "Status", cell: (row) => status(row.is_active) },
            {
              header: "Actions",
              align: "right",
              cell: (row) =>
                can("organization.manage") && (
                  <Button variant="link" size="inline" onClick={() => setBranch(row)}>
                    Edit {row.name}
                  </Button>
                ),
            },
          ]}
        />
      </Card>
      {can("devices.manage") && (
        <Card>
          <CardHeader title="Tills">
            <Button size="sm" onClick={() => setDevice("new")}>
              <Plus className="size-4" aria-hidden /> Add till
            </Button>
          </CardHeader>
          <DataTable
            label="Tills"
            rows={devices.data}
            rowKey={(row) => row.id}
            error={devices.error}
            retry={() => void devices.refetch()}
            empty="No tills yet"
            emptyHint="Add one for each computer, tablet or phone that sells. Its code appears on receipts."
            columns={[
              { header: "Name", cell: (row) => <span className="font-medium">{row.name}</span> },
              { header: "Code", cell: (row) => row.code },
              {
                header: "Branch",
                cell: (row) =>
                  branches.data?.find((item) => item.id === row.branch_id)?.name ?? "–",
              },
              { header: "Status", cell: (row) => status(row.is_active) },
              {
                header: "Actions",
                align: "right",
                cell: (row) => (
                  <Button variant="link" size="inline" onClick={() => setDevice(row)}>
                    Edit {row.name}
                  </Button>
                ),
              },
            ]}
          />
        </Card>
      )}
      {branch && (
        <BranchDialog
          key={branch === "new" ? "new" : branch.id}
          branch={branch === "new" ? null : branch}
          onClose={() => setBranch(null)}
        />
      )}
      {device && (
        <DeviceDialog
          key={device === "new" ? "new" : device.id}
          device={device === "new" ? null : device}
          onClose={() => setDevice(null)}
        />
      )}
    </div>
  );
}

const branchSchema = z.object({
  name: requiredText("Enter the branch name"),
  code,
  phone: optionalText(50),
  address: optionalText(500),
  is_active: z.boolean(),
});

function BranchDialog({ branch, onClose }: { branch: Branch | null; onClose: () => void }) {
  const create = useOrgWrite("post", "/branches");
  const update = useOrgWrite("patch", "/branches/{branch_id}");
  const form = useZodForm(branchSchema, {
    name: branch?.name ?? "",
    code: branch?.code ?? "",
    phone: branch?.phone ?? "",
    address: branch?.address ?? "",
    is_active: branch?.is_active ?? true,
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={branch ? `Edit ${branch.name}` : "Add branch"}
      form={form}
      success="Branch saved"
      onClose={onClose}
      onSubmit={({ code: branchCode, is_active, ...values }) =>
        branch
          ? update.mutateAsync({ path: { branch_id: branch.id }, body: { ...values, is_active } })
          : create.mutateAsync({ body: { ...values, code: branchCode } })
      }
    >
      <Field label="Name" error={errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      {!branch && (
        <Field
          label="Short code"
          hint="Appears on receipt numbers. It cannot be changed later."
          error={errors.code?.message}
        >
          <Input maxLength={8} {...form.register("code")} />
        </Field>
      )}
      <Field label="Phone" optional error={errors.phone?.message}>
        <Input type="tel" {...form.register("phone")} />
      </Field>
      <Field label="Address" optional error={errors.address?.message}>
        <Input {...form.register("address")} />
      </Field>
      {branch && <Checkbox label="This branch is open" {...form.register("is_active")} />}
    </FormDialog>
  );
}

const deviceSchema = z.object({
  branch_id: z.string().min(1, "Choose a branch"),
  name: requiredText("Enter a name"),
  code,
  is_active: z.boolean(),
});

function DeviceDialog({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const { branches, branch } = useOrganization();
  const create = useOrgWrite("post", "/devices");
  const update = useOrgWrite("patch", "/devices/{device_id}");
  const form = useZodForm(deviceSchema, {
    branch_id: device?.branch_id ?? branch.id,
    name: device?.name ?? "",
    code: device?.code ?? "",
    is_active: device?.is_active ?? true,
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title={device ? `Edit ${device.name}` : "Add till"}
      form={form}
      success="Till saved"
      onClose={onClose}
      onSubmit={({ name, is_active, ...values }) =>
        device
          ? update.mutateAsync({ path: { device_id: device.id }, body: { name, is_active } })
          : create.mutateAsync({ body: { ...values, name } })
      }
    >
      <Field label="Name" hint="For example, Front counter." error={errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      {!device && (
        <>
          <Field label="Branch" error={errors.branch_id?.message}>
            <Select {...form.register("branch_id")}>
              {branches.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Short code" hint="For example, T01." error={errors.code?.message}>
            <Input maxLength={8} {...form.register("code")} />
          </Field>
        </>
      )}
      {device && <Checkbox label="This till is in use" {...form.register("is_active")} />}
    </FormDialog>
  );
}
