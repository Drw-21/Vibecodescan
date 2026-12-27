"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { ErrorState, Loading, Notice } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { useLinkToken } from "@/hooks/use-link-token";
import { useSession, useSignedIn } from "@/hooks/use-session";
import { showServerErrors, useZodForm } from "@/hooks/use-zod-form";
import { callAccount } from "@/lib/api";
import { acceptSchema } from "./schemas";

export function InvitationForm() {
  const token = useLinkToken();
  const router = useRouter();
  const session = useSession();
  const signedIn = useSignedIn();
  const preview = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => callAccount("post", "/auth/invitation/preview", { token: token ?? "" }),
    enabled: token !== null,
    retry: false,
  });
  const form = useZodForm(acceptSchema, { full_name: "", password: "" });
  const { errors, isSubmitting } = form.formState;

  const accept = async (details: { full_name?: string; password?: string }) => {
    try {
      const me = await callAccount("post", "/auth/invitation/accept", {
        token: token ?? "",
        ...details,
      });
      signedIn(me);
      router.replace("/");
    } catch (error) {
      showServerErrors(form, error);
    }
  };

  if (preview.error) return <ErrorState error={preview.error} />;
  if (!preview.data || session.data === undefined) return <Loading />;
  const { organization_name, email, has_account } = preview.data;
  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={
        has_account
          ? (event) => {
              event.preventDefault();
              void accept({});
            }
          : form.handleSubmit(accept)
      }
    >
      <h1 className="text-xl font-semibold">Join {organization_name}</h1>
      <p className="text-sm text-muted">This invitation is for {email}.</p>
      {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
      {has_account && session.data?.user.email !== email ? (
        <Notice>
          You already have an account.{" "}
          <Link className="underline" href="/login">
            Sign in as {email}
          </Link>
          , then open this link again.
        </Notice>
      ) : (
        <>
          {!has_account && (
            <>
              <Field label="Your name" error={errors.full_name?.message}>
                <Input autoComplete="name" {...form.register("full_name")} />
              </Field>
              <Field
                label="Choose a password"
                hint="At least 10 characters."
                error={errors.password?.message}
              >
                <Input type="password" autoComplete="new-password" {...form.register("password")} />
              </Field>
            </>
          )}
          <Button type="submit" className="w-full" busy={isSubmitting}>
            Accept invitation
          </Button>
        </>
      )}
    </form>
  );
}
