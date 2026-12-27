"use client";

import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { Card } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { fixed, multiply, ratio, toText } from "@/lib/money";
import { amount, optionalText, percent } from "@/lib/validation";

const HUNDRED = fixed(100);

const schema = z.object({
  name: z.string().trim().min(1, "Enter the business name").max(200),
  legal_name: optionalText(200),
  tax_number: optionalText(50),
  phone: optionalText(50),
  address: optionalText(500),
  receipt_footer: optionalText(500),
  tax_registered: z.boolean(),
  prices_include_tax: z.boolean(),
  pharmacy_enabled: z.boolean(),
  attendance_enabled: z.boolean(),
  analyst_enabled: z.boolean(),
  discount_percent: percent,
  loyalty_spend_per_point: amount,
  loyalty_point_value: amount,
  offline_limit_hours: z.coerce.number<string>().int().min(1).max(168),
});

export function BusinessSettings() {
  const { settings, can } = useOrganization();
  const notify = useToast();
  const save = useOrgWrite("patch", "/settings");
  const form = useZodForm(schema, {
    name: settings.name,
    legal_name: settings.legal_name ?? "",
    tax_number: settings.tax_number ?? "",
    phone: settings.phone ?? "",
    address: settings.address ?? "",
    receipt_footer: settings.receipt_footer ?? "",
    tax_registered: settings.tax_registered,
    prices_include_tax: settings.prices_include_tax,
    pharmacy_enabled: settings.pharmacy_enabled,
    attendance_enabled: settings.attendance_enabled,
    analyst_enabled: settings.analyst_enabled,
    discount_percent: toText(multiply(fixed(settings.cashier_discount_limit), HUNDRED)),
    loyalty_spend_per_point: toText(fixed(settings.loyalty_spend_per_point)),
    loyalty_point_value: toText(fixed(settings.loyalty_point_value)),
    offline_limit_hours: String(settings.offline_limit_hours),
  });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async ({ discount_percent, ...values }) => {
    try {
      await save.mutateAsync({
        body: {
          ...values,
          cashier_discount_limit: toText(ratio(fixed(discount_percent), HUNDRED)),
        },
      });
      notify("Settings saved");
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate>
      <fieldset disabled={!can("organization.manage")} className="max-w-3xl space-y-5">
        {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <Field label="Business name" error={errors.name?.message}>
            <Input {...form.register("name")} />
          </Field>
          <Field label="Registered name" optional error={errors.legal_name?.message}>
            <Input {...form.register("legal_name")} />
          </Field>
          <Field label="Phone" optional error={errors.phone?.message}>
            <Input type="tel" {...form.register("phone")} />
          </Field>
          <Field label="Tax number (TIN)" optional error={errors.tax_number?.message}>
            <Input {...form.register("tax_number")} />
          </Field>
          <Field label="Address" optional error={errors.address?.message}>
            <Textarea {...form.register("address")} />
          </Field>
          <Field label="Message on receipts" optional error={errors.receipt_footer?.message}>
            <Textarea {...form.register("receipt_footer")} />
          </Field>
        </Card>
        <Card className="space-y-4 p-5">
          <Checkbox
            label="Registered for sales tax (VAT)"
            hint="Turn this on only if the business is registered. Your accountant can confirm."
            {...form.register("tax_registered")}
          />
          <Checkbox
            label="My prices already include tax"
            {...form.register("prices_include_tax")}
          />
          <Checkbox
            label="Pharmacy features"
            hint="Batches, expiry, prescriptions and controlled medicines."
            {...form.register("pharmacy_enabled")}
          />
          <Checkbox
            label="Record working hours"
            hint="Staff start and end work from their Overview page."
            {...form.register("attendance_enabled")}
          />
          <Checkbox
            label="AI business analyst"
            hint="Sends questions and summary figures, including product, branch and supplier names, to an outside AI service (Anthropic). Names of customers, patients and staff in your records are not sent."
            {...form.register("analyst_enabled")}
          />
        </Card>
        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <Field
            label="Largest discount a cashier can give (%)"
            hint="Larger discounts need a manager's PIN."
            error={errors.discount_percent?.message}
          >
            <Input inputMode="decimal" {...form.register("discount_percent")} />
          </Field>
          <Field
            label="Hours a till may sell offline"
            hint="After this it must connect again."
            error={errors.offline_limit_hours?.message}
          >
            <Input inputMode="numeric" {...form.register("offline_limit_hours")} />
          </Field>
          <Field
            label={`Spending for 1 loyalty point (${settings.currency})`}
            hint="Use 0 to switch loyalty points off."
            error={errors.loyalty_spend_per_point?.message}
          >
            <Input inputMode="decimal" {...form.register("loyalty_spend_per_point")} />
          </Field>
          <Field
            label={`Value of 1 point when used (${settings.currency})`}
            error={errors.loyalty_point_value?.message}
          >
            <Input inputMode="decimal" {...form.register("loyalty_point_value")} />
          </Field>
        </Card>
        {can("organization.manage") && (
          <Button type="submit" busy={isSubmitting}>
            Save settings
          </Button>
        )}
      </fieldset>
    </form>
  );
}
