"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { useSignedIn } from "@/hooks/use-session";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { ApiError, callAccount } from "@/lib/api";
import { loginSchema } from "./schemas";

/** Only allows returning to our own pages after signing in. */
export function safeReturnPath(value: string | null): string {
  return value && /^\/(?![/\\])/.test(value) ? value : "/";
}

export function LoginForm() {
  const router = useRouter();
  const signedIn = useSignedIn();
  const returnTo = safeReturnPath(useSearchParams().get("next"));
  const [needsCode, setNeedsCode] = useState(false);
  const form = useZodForm(loginSchema, { email: "", password: "", one_time_code: "" });
  const { errors, isSubmitting } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    try {
      signedIn(
        await callAccount("post", "/auth/login", {
          ...values,
          one_time_code: values.one_time_code || null,
        }),
      );
      router.replace(returnTo);
    } catch (error) {
      if (error instanceof ApiError && error.code === "one_time_code_required") setNeedsCode(true);
      else showServerErrors(form, error);
    }
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">Sign in</h1>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      <Field label="Email" error={errors.email?.message}>
        <Input type="email" autoComplete="username" {...form.register("email")} />
      </Field>
      <Field label="Password" error={errors.password?.message}>
        <Input type="password" autoComplete="current-password" {...form.register("password")} />
      </Field>
      {needsCode && (
        <Field
          label="6-digit code"
          hint="Open your authenticator app to see the code."
          error={errors.one_time_code?.message}
        >
          <Input
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            {...form.register("one_time_code")}
          />
        </Field>
      )}
      <Button type="submit" className="w-full" busy={isSubmitting}>
        Sign in
      </Button>
      <p className="flex justify-between text-sm">
        <Link className="text-brand hover:underline" href="/forgot-password">
          Forgot password?
        </Link>
        <Link className="text-brand hover:underline" href="/register">
          Create an account
        </Link>
      </p>
    </form>
  );
}
