"use client";

import { useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/field";
import { FormDialog } from "@/components/ui/form-dialog";
import { Card } from "@/components/ui/layout";
import { useToast } from "@/components/ui/toast";
import { useOrganization, useOrgWrite } from "@/hooks/use-organization";
import { useSession } from "@/hooks/use-session";
import { useZodForm } from "@/hooks/use-zod-form";
import { callAccount } from "@/lib/api";

export function AccountSettings() {
  const { access } = useOrganization();
  const session = useSession();
  const notify = useToast();
  const [open, setOpen] = useState<"pin" | "two-step" | null>(null);
  const [secret, setSecret] = useState("");
  const twoStep = session.data?.user.totp_enabled ?? false;

  const beginTwoStep = async () => {
    try {
      setSecret((await callAccount("post", "/auth/two-step/setup")).secret);
      setOpen("two-step");
    } catch (error) {
      notify((error as Error).message, "error");
    }
  };

  return (
    <Card className="max-w-3xl divide-y divide-line">
      <Row
        title="Approval PIN"
        done={access.has_pin}
        text="Managers use this short number to approve discounts and refunds at someone else's till."
        action={
          <Button variant="secondary" size="sm" onClick={() => setOpen("pin")}>
            {access.has_pin ? "Change PIN" : "Set PIN"}
          </Button>
        }
      />
      <Row
        title="Two-step sign-in"
        done={twoStep}
        text="Also asks for a code from your phone, so a stolen password is not enough."
        action={
          !twoStep && (
            <Button variant="secondary" size="sm" onClick={() => void beginTwoStep()}>
              Turn on
            </Button>
          )
        }
      />
      {open === "pin" && <PinDialog onClose={() => setOpen(null)} />}
      {open === "two-step" && (
        <TwoStepDialog
          secret={secret}
          onClose={() => {
            setOpen(null);
            setSecret("");
            void session.refetch();
          }}
        />
      )}
    </Card>
  );
}

function Row(props: { title: string; text: string; done: boolean; action: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 p-5">
      <div className="max-w-xl">
        <h2 className="flex items-center gap-2 font-medium">
          {props.title} {props.done ? <Badge tone="good">On</Badge> : <Badge>Off</Badge>}
        </h2>
        <p className="mt-1 text-sm text-muted">{props.text}</p>
      </div>
      {props.action}
    </div>
  );
}

const pinSchema = z.object({
  pin: z.string().regex(/^\d{4,8}$/, "Use 4 to 8 digits"),
  password: z.string().min(1, "Enter your password"),
});

function PinDialog({ onClose }: { onClose: () => void }) {
  const save = useOrgWrite("put", "/me/pin");
  const form = useZodForm(pinSchema, { pin: "", password: "" });
  const { errors } = form.formState;
  return (
    <FormDialog
      title="Approval PIN"
      form={form}
      success="PIN saved"
      onClose={onClose}
      onSubmit={(body) => save.mutateAsync({ body })}
    >
      <Field label="New PIN" hint="4 to 8 digits. Keep it private." error={errors.pin?.message}>
        <Input
          type="password"
          inputMode="numeric"
          autoComplete="off"
          maxLength={8}
          {...form.register("pin")}
        />
      </Field>
      <Field label="Your password" error={errors.password?.message}>
        <Input type="password" autoComplete="current-password" {...form.register("password")} />
      </Field>
    </FormDialog>
  );
}

const codeSchema = z.object({ one_time_code: z.string().regex(/^\d{6}$/, "Enter the 6 digits") });

function TwoStepDialog({ secret, onClose }: { secret: string; onClose: () => void }) {
  const form = useZodForm(codeSchema, { one_time_code: "" });
  return (
    <FormDialog
      title="Turn on two-step sign-in"
      form={form}
      submitLabel="Turn on"
      success="Two-step sign-in is on"
      onClose={onClose}
      onSubmit={(body) => callAccount("post", "/auth/two-step/enable", body)}
    >
      <ol className="list-decimal space-y-2 pl-5 text-sm">
        <li>Open an authenticator app on your phone and choose to enter a setup key.</li>
        <li>
          Type this key:
          <code className="mt-1 block rounded-control bg-canvas p-3 text-base font-semibold tracking-wider break-all">
            {secret.match(/.{1,4}/g)?.join(" ")}
          </code>
        </li>
        <li>Enter the 6-digit code the app shows.</li>
      </ol>
      <Field label="6-digit code" error={form.formState.errors.one_time_code?.message}>
        <Input
          inputMode="numeric"
          autoComplete="one-time-code"
          {...form.register("one_time_code")}
        />
      </Field>
    </FormDialog>
  );
}
