import { CircleAlert, CloudOff } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError, NetworkError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Button } from "./button";

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "good" | "warning" | "danger" | "info";
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        {
          neutral: "bg-black/5 text-muted",
          good: "bg-brand-soft text-brand-strong",
          warning: "bg-warning-soft text-warning",
          danger: "bg-danger-soft text-danger",
          info: "bg-info-soft text-info",
        }[tone],
      )}
    >
      {children}
    </span>
  );
}

export function Notice({
  tone = "info",
  title,
  children,
}: {
  tone?: "info" | "good" | "warning" | "danger";
  title?: string;
  children: ReactNode;
}) {
  return (
    <div
      role={tone === "danger" ? "alert" : undefined}
      className={cn(
        "rounded-control px-4 py-3 text-sm",
        {
          info: "bg-info-soft text-info",
          good: "bg-brand-soft text-brand-strong",
          warning: "bg-warning-soft text-warning",
          danger: "bg-danger-soft text-danger",
        }[tone],
      )}
    >
      {title && <p className="font-semibold">{title}</p>}
      {children}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const offline = error instanceof NetworkError;
  const Icon = offline ? CloudOff : CircleAlert;
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-6 py-12 text-center">
      <Icon className="size-8 text-danger" aria-hidden />
      <p className="max-w-md">
        {error instanceof Error ? error.message : "Something went wrong. Please try again."}
      </p>
      {error instanceof ApiError && error.status >= 500 && error.requestId && (
        <p className="text-sm text-muted">Reference for support: {error.requestId}</p>
      )}
      {retry && (
        <Button variant="secondary" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-3 p-5">
      {[90, 70, 80].map((width) => (
        <div
          key={width}
          className="h-4 animate-pulse rounded bg-black/8"
          style={{ width: `${width}%` }}
        />
      ))}
    </div>
  );
}
