"use client";

import Link from "next/link";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { Card, PageHeader } from "@/components/ui/layout";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { amount } from "@/lib/validation";
import type { Device } from "./till-screen";

const schema = z.object({ opening_float: amount });

export function OpenTill({
  devices,
  device,
  onChoose,
}: {
  devices: Device[];
  device: Device | undefined;
  onChoose: (id: string) => void;
}) {
  const { id, settings, branch, can } = useOrganization();
  const open = useOrgWrite("post", "/shifts");
  const form = useZodForm(schema, { opening_float: "0" });
  const { errors, isSubmitting } = form.formState;
  if (!device) {
    return (
      <>
        <PageHeader title="Till" />
        <Notice tone="info" title={`${branch.name} has no till yet`}>
          {can("devices.manage") ? (
            <Link className="font-medium underline" href={`/o/${id}/settings`}>
              Add one under Business and staff, Branches and tills
            </Link>
          ) : (
            "Ask a manager to add one."
          )}
        </Notice>
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="Open the till"
        description="Count the cash in the drawer before you start."
      />
      <Card className="max-w-md p-5">
        <form
          noValidate
          className="space-y-4"
          onSubmit={form.handleSubmit(async (values) => {
            try {
              await open.mutateAsync({ body: { device_id: device.id, ...values } });
            } catch (error) {
              showServerErrors(form, error);
            }
          })}
        >
          {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
          <Field label="Till">
            <Select value={device.id} onChange={(event) => onChoose(event.target.value)}>
              {devices.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field
            label={`Cash in the drawer (${settings.currency})`}
            error={errors.opening_float?.message}
          >
            <Input inputMode="decimal" {...form.register("opening_float")} />
          </Field>
          <Button type="submit" busy={isSubmitting} className="w-full">
            Open till
          </Button>
        </form>
      </Card>
    </>
  );
}
