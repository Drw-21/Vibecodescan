"use client";

import type { ReactNode } from "react";
import type { FieldValues, UseFormReturn } from "react-hook-form";
import { showServerErrors } from "@/hooks/use-zod-form";
import { Button } from "./button";
import { Dialog } from "./dialog";
import { Notice } from "./feedback";
import { useToast } from "./toast";

interface FormDialogProps<Input extends FieldValues, Output extends FieldValues> {
  title: string;
  description?: string;
  form: UseFormReturn<Input, unknown, Output>;
  onSubmit: (values: Output) => Promise<unknown>;
  onClose: () => void;
  submitLabel?: string;
  danger?: boolean;
  success: string;
  size?: "md" | "lg" | "xl";
  children: ReactNode;
}

/** A form in a dialog: shows problems in place, and closes only after the server accepts. */
export function FormDialog<Input extends FieldValues, Output extends FieldValues>({
  title,
  description,
  form,
  onSubmit,
  onClose,
  submitLabel = "Save",
  danger,
  success,
  size,
  children,
}: FormDialogProps<Input, Output>) {
  const notify = useToast();
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (values) => {
    try {
      await onSubmit(values);
    } catch (error) {
      showServerErrors(form, error);
      return;
    }
    notify(success);
    onClose();
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !isSubmitting && onClose()}
      title={title}
      description={description}
      size={size}
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        {errors.root && <Notice tone="danger">{errors.root.message}</Notice>}
        {children}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" variant={danger ? "danger" : "primary"} busy={isSubmitting}>
            {submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
