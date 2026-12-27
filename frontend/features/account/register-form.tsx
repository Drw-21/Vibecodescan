"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { useSignedIn } from "@/hooks/use-session";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { callAccount } from "@/lib/api";
import { registerSchema } from "./schemas";

export function RegisterForm() {
  const router = useRouter();
  const signedIn = useSignedIn();
  const form = useZodForm(registerSchema, { full_name: "", email: "", password: "" });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (values) => {
    try {
      signedIn(await callAccount("post", "/auth/register", values));
      router.replace("/organizations/new");
    } catch (error) {
      showServerErrors(form, error);
    }
  });
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">Create your account</h1>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      <Field label="Your name" error={errors.full_name?.message}>
        <Input autoComplete="name" {...form.register("full_name")} />
      </Field>
      <Field label="Email" error={errors.email?.message}>
        <Input type="email" autoComplete="username" {...form.register("email")} />
      </Field>
      <Field label="Password" hint="At least 10 characters." error={errors.password?.message}>
        <Input type="password" autoComplete="new-password" {...form.register("password")} />
      </Field>
      <Button type="submit" className="w-full" busy={isSubmitting}>
        Create account
      </Button>
      <p className="text-sm">
        Already have an account?{" "}
        <Link className="text-brand hover:underline" href="/login">
          Sign in
        </Link>
      </p>
    </form>
  );
}
