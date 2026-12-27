"use client";

import { ErrorState } from "@/components/ui/feedback";

export default function PageError({ error, reset }: { error: Error; reset: () => void }) {
  console.error(error);
  return (
    <ErrorState error={new Error("This page had a problem. Please try again.")} retry={reset} />
  );
}
