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
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgGet, useOrgWrite } from "@/hooks/use-organization";
import { useZodForm } from "@/hooks/use-zod-form";
import type { OrgResult } from "@/lib/api";
import { formatDateTime } from "@/lib/dates";

type Member = OrgResult<"get", "/members">[number];

export function Staff() {
  const { settings, branches } = useOrganization();
  const notify = useToast();
  const members = useOrgGet("/members");
  const invitations = useOrgGet("/invitations");
  const roles = useOrgGet("/roles");
  const revoke = useOrgWrite("delete", "/invitations/{invitation_id}");
  const [inviting, setInviting] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const pending = invitations.data?.filter((item) => !item.accepted_at && !item.revoked_at);
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="People">
          <Button size="sm" onClick={() => setInviting(true)} disabled={!roles.data}>
            <Plus className="size-4" aria-hidden /> Invite someone
          </Button>
        </CardHeader>
        <DataTable
          label="People"
          rows={members.data}
          rowKey={(row) => row.id}
          error={members.error}
          retry={() => void members.refetch()}
          empty="No staff yet"
          columns={[
            {
              header: "Name",
              cell: (row) => (
                <>
                  <p className="font-medium">{row.full_name}</p>
                  <p className="text-muted">{row.email}</p>
                </>
              ),
            },
            { header: "Role", cell: (row) => row.roles.join(", ") },
            {
              header: "Branches",
              secondary: true,
              cell: (row) =>
                row.all_branches
                  ? "All"
                  : branches
                      .filter((item) => row.branch_ids.includes(item.id))
                      .map((item) => item.name)
                      .join(", ") || "–",
            },
            {
              header: "Status",
              cell: (row) =>
                row.is_active ? <Badge tone="good">Active</Badge> : <Badge>No access</Badge>,
            },
            {
              header: "Actions",
              align: "right",
              cell: (row) => (
                <Button variant="link" size="inline" onClick={() => setEditing(row)}>
                  Edit<span className="sr-only"> {row.full_name}</span>
                </Button>
              ),
            },
          ]}
        />
      </Card>
      {!!pending?.length && (
        <Card>
          <CardHeader title="Waiting to join" />
          <DataTable
            label="Invitations"
            rows={pending}
            rowKey={(row) => row.id}
            empty=""
            columns={[
              { header: "Email", cell: (row) => row.email },
              {
                header: "Role",
                cell: (row) => roles.data?.find((role) => role.id === row.role_id)?.name ?? "–",
              },
              {
                header: "Link expires",
                secondary: true,
                cell: (row) => formatDateTime(row.expires_at, settings.timezone),
              },
              {
                header: "Actions",
                align: "right",
                cell: (row) => (
                  <Button
                    variant="link"
                    size="inline"
                    onClick={() =>
                      revoke.mutate(
                        { path: { invitation_id: row.id } },
                        {
                          onSuccess: () => notify("Invitation cancelled"),
                          onError: (error) => notify(error.message, "error"),
                        },
                      )
                    }
                  >
                    Cancel<span className="sr-only"> invitation for {row.email}</span>
                  </Button>
                ),
              },
            ]}
          />
        </Card>
      )}
      {inviting && <InviteDialog onClose={() => setInviting(false)} />}
      {editing && (
        <MemberDialog key={editing.id} member={editing} onClose={() => setEditing(null)} />
      )}
    </div>
  );
}

const access = z.object({
  role_id: z.string().min(1, "Choose a role"),
  all_branches: z.boolean(),
  branch_ids: z.array(z.string()),
});
const needsBranch = (value: z.infer<typeof access>) =>
  value.all_branches || value.branch_ids.length > 0;
const branchMessage = { path: ["branch_ids"], message: "Choose at least one branch" };
const inviteSchema = access
  .extend({ email: z.email("Enter a valid email address") })
  .refine(needsBranch, branchMessage);
const memberSchema = access.extend({ is_active: z.boolean() }).refine(needsBranch, branchMessage);

function InviteDialog({ onClose }: { onClose: () => void }) {
  const { branches } = useOrganization();
  const roles = useOrgGet("/roles");
  const invite = useOrgWrite("post", "/invitations");
  const form = useZodForm(inviteSchema, {
    email: "",
    role_id: roles.data?.find((role) => role.name === "Cashier")?.id ?? "",
    all_branches: branches.length === 1,
    branch_ids: [],
  });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Invite someone"
      description="They get an email with a link to join."
      submitLabel="Send invitation"
      success="Invitation sent"
      form={form}
      onClose={onClose}
      onSubmit={({ all_branches, branch_ids, ...values }) =>
        invite.mutateAsync({
          body: {
            ...values,
            branch_access: { all_branches, branch_ids: all_branches ? [] : branch_ids },
          },
        })
      }
    >
      <Field label="Email" error={errors.email?.message}>
        <Input type="email" {...form.register("email")} />
      </Field>
      <Field label="Role" error={errors.role_id?.message}>
        <Select {...form.register("role_id")}>
          <option value="">Choose a role</option>
          {roles.data?.map((role) => (
            <option key={role.id} value={role.id}>
              {role.name}
            </option>
          ))}
        </Select>
      </Field>
      <BranchChoice
        all={form.watch("all_branches")}
        registerAll={form.register("all_branches")}
        registerOne={form.register("branch_ids")}
        error={errors.branch_ids?.message}
      />
    </FormDialog>
  );
}

function MemberDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const roles = useOrgGet("/roles");
  const update = useOrgWrite("patch", "/members/{membership_id}");
  const form = useZodForm(memberSchema, {
    role_id: member.role_ids[0] ?? "",
    all_branches: member.all_branches,
    branch_ids: member.branch_ids,
    is_active: member.is_active,
  });
  const { errors, dirtyFields } = form.formState;
  return (
    <FormDialog
      title={member.full_name}
      description={member.email}
      success="Changes saved"
      form={form}
      onClose={onClose}
      onSubmit={({ role_id, all_branches, branch_ids, is_active }) =>
        update.mutateAsync({
          path: { membership_id: member.id },
          body: {
            // Someone may hold several roles, so roles are replaced only when changed here.
            role_ids: dirtyFields.role_id ? [role_id] : undefined,
            branch_access: { all_branches, branch_ids: all_branches ? [] : branch_ids },
            is_active,
          },
        })
      }
    >
      <Field label="Role" error={errors.role_id?.message}>
        <Select {...form.register("role_id")}>
          {roles.data?.map((role) => (
            <option key={role.id} value={role.id}>
              {role.name}
            </option>
          ))}
        </Select>
      </Field>
      <BranchChoice
        all={form.watch("all_branches")}
        registerAll={form.register("all_branches")}
        registerOne={form.register("branch_ids")}
        error={errors.branch_ids?.message}
      />
      <Checkbox
        label="Can sign in to this business"
        hint="Turn this off when someone leaves. Their past records stay."
        {...form.register("is_active")}
      />
    </FormDialog>
  );
}

function BranchChoice({
  all,
  registerAll,
  registerOne,
  error,
}: {
  all: boolean;
  registerAll: object;
  registerOne: object;
  error?: string;
}) {
  const { branches } = useOrganization();
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 text-sm font-medium">Where can they work?</legend>
      <Checkbox label="All branches, including new ones" {...registerAll} />
      {!all &&
        branches.map((branch) => (
          <Checkbox key={branch.id} label={branch.name} value={branch.id} {...registerOne} />
        ))}
      {error && <p className="text-sm text-danger">{error}</p>}
    </fieldset>
  );
}
