import { zodResolver } from "@hookform/resolvers/zod";
import {
  useForm,
  type DefaultValues,
  type FieldValues,
  type Path,
  type UseFormReturn,
} from "react-hook-form";
import type { z } from "zod";
import { ApiError } from "@/lib/api";

export function useZodForm<Input extends FieldValues, Output extends FieldValues>(
  schema: z.ZodType<Output, Input>,
  defaultValues: DefaultValues<Input>,
): UseFormReturn<Input, unknown, Output> {
  return useForm<Input, unknown, Output>({ resolver: zodResolver(schema), defaultValues });
}

/** Shows server-side problems beside the right field, or at the top of the form. */
export function showServerErrors<Input extends FieldValues, Output>(
  form: UseFormReturn<Input, unknown, Output>,
  error: unknown,
): void {
  const known = new Set(Object.keys(form.getValues()));
  const fields = error instanceof ApiError ? error.fields : [];
  const matched = fields.filter((item) => known.has(item.field));
  for (const item of matched) {
    form.setError(item.field as Path<Input>, { message: item.message });
  }
  if (matched.length === 0) {
    const detail = fields.map((item) => item.message).join(". ");
    form.setError("root", {
      message: detail || (error instanceof Error ? error.message : "Something went wrong."),
    });
  }
}
