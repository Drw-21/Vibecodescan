"use client";

import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { useOrgGet } from "@/hooks/use-organization";

export interface Approval {
  membership_id: string;
  pin: string;
}

/** A manager types their own PIN on the cashier's screen. */
export function ApprovalFields({
  reason,
  value,
  onChange,
}: {
  reason: string;
  value: Approval;
  onChange: (value: Approval) => void;
}) {
  const approvers = useOrgGet("/approvers");
  return (
    <fieldset className="space-y-3 rounded-control bg-canvas p-3">
      <legend className="sr-only">Manager approval</legend>
      <Notice tone="warning">{reason}</Notice>
      {approvers.data?.length === 0 ? (
        <p className="text-sm">
          Nobody has set a PIN yet. A manager can set one under Business and staff, My account.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Field label="Manager">
            <Select
              value={value.membership_id}
              onChange={(event) => onChange({ ...value, membership_id: event.target.value })}
            >
              <option value="">Choose</option>
              {approvers.data?.map((person) => (
                <option key={person.membership_id} value={person.membership_id}>
                  {person.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="PIN">
            <Input
              type="password"
              inputMode="numeric"
              autoComplete="off"
              value={value.pin}
              onChange={(event) => onChange({ ...value, pin: event.target.value })}
            />
          </Field>
        </div>
      )}
    </fieldset>
  );
}
