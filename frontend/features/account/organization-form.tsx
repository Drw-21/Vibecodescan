"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/field";
import { SESSION_KEY, useSession } from "@/hooks/use-session";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { callAccount } from "@/lib/api";
import { organizationSchema } from "./schemas";

export function OrganizationForm() {
  const router = useRouter();
  const client = useQueryClient();
  const session = useSession();
  useEffect(() => {
    if (session.data === null) router.replace("/login");
  }, [router, session.data]);
  const form = useZodForm(organizationSchema, {
    name: "",
    kind: "pharmacy",
    currency: "UGX",
    branch_name: "Main branch",
    branch_code: "MAIN",
  });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async ({ kind, ...values }) => {
    try {
      const created = await callAccount("post", "/organizations", {
        ...values,
        industry: kind,
        pharmacy_enabled: kind === "pharmacy",
      });
      await client.invalidateQueries({ queryKey: SESSION_KEY });
      router.replace(`/o/${created.id}/dashboard`);
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">Set up your business</h1>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      <Field label="Business name" error={errors.name?.message}>
        <Input autoComplete="organization" {...form.register("name")} />
      </Field>
      <Field label="Type of business" error={errors.kind?.message}>
        <Select {...form.register("kind")}>
          <option value="pharmacy">Pharmacy or drug shop</option>
          <option value="general_retail">Shop</option>
          <option value="supermarket">Supermarket</option>
          <option value="hardware">Hardware store</option>
          <option value="other">Something else</option>
        </Select>
      </Field>
      <Field
        label="Currency"
        hint="This cannot be changed later, because your accounts depend on it."
        error={errors.currency?.message}
      >
        <Input maxLength={3} {...form.register("currency")} />
      </Field>
      <div className="grid grid-cols-2 gap-4">
        <Field label="First branch" error={errors.branch_name?.message}>
          <Input {...form.register("branch_name")} />
        </Field>
        <Field label="Branch code" hint="Appears on receipts." error={errors.branch_code?.message}>
          <Input maxLength={8} {...form.register("branch_code")} />
        </Field>
      </div>
      <Button type="submit" className="w-full" busy={isSubmitting}>
        Create business
      </Button>
    </form>
  );
}
