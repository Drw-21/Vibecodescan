"use client";

import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { useOrgGet } from "@/hooks/use-organization";

export interface Approval {
  membership_id: string;
  pin: string;
}

/** A manager or pharmacist types their own PIN on the cashier's screen. */
export function ApprovalFields({
  reason,
  who = "Manager",
  value,
  onChange,
}: {
  reason: string;
  who?: "Manager" | "Pharmacist";
  value: Approval;
  onChange: (value: Approval) => void;
}) {
  const approvers = useOrgGet("/approvers");
  return (
    <fieldset className="space-y-3 rounded-control bg-canvas p-3">
      <legend className="sr-only">{who} approval</legend>
      <Notice tone="warning">{reason}</Notice>
      {approvers.data?.length === 0 ? (
        <p className="text-sm">
          Nobody has set a PIN yet. The {who.toLowerCase()} can set one under Business and staff, My
          account.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Field label={who}>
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
          <Field label={who === "Manager" ? "PIN" : `${who}'s PIN`}>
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
