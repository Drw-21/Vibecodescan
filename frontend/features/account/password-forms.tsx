"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { useLinkToken } from "@/hooks/use-link-token";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { callAccount } from "@/lib/api";
import { forgotSchema, resetSchema } from "./schemas";

export function ForgotPasswordForm() {
  const [sent, setSent] = useState(false);
  const form = useZodForm(forgotSchema, { email: "" });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (values) => {
    try {
      await callAccount("post", "/auth/password-reset", values);
      setSent(true);
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">Reset your password</h1>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      {sent ? (
        <Notice>If this email has an account, a link is on its way. Check your inbox.</Notice>
      ) : (
        <>
          <Field label="Email" error={errors.email?.message}>
            <Input type="email" autoComplete="username" {...form.register("email")} />
          </Field>
          <Button type="submit" className="w-full" busy={isSubmitting}>
            Send reset link
          </Button>
        </>
      )}
      <Link className="block text-sm text-brand hover:underline" href="/login">
        Back to sign in
      </Link>
    </form>
  );
}

export function ResetPasswordForm() {
  const token = useLinkToken();
  const [done, setDone] = useState(false);
  const form = useZodForm(resetSchema, { password: "" });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (values) => {
    try {
      await callAccount("post", "/auth/password-reset/confirm", { token: token ?? "", ...values });
      setDone(true);
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">Choose a new password</h1>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      {done ? (
        <Notice>Your password is changed. You can now sign in.</Notice>
      ) : (
        <>
          <Field
            label="New password"
            hint="At least 10 characters."
            error={errors.password?.message}
          >
            <Input type="password" autoComplete="new-password" {...form.register("password")} />
          </Field>
          <Button type="submit" className="w-full" busy={isSubmitting} disabled={!token}>
            Change password
          </Button>
        </>
      )}
      <Link className="block text-sm text-brand hover:underline" href="/login">
        Go to sign in
      </Link>
    </form>
  );
}
