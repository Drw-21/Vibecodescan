"use client";

import { CircleAlert, CircleCheck, X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";

interface Toast {
  id: number;
  kind: "success" | "error";
  message: string;
}
type Notify = (message: string, kind?: Toast["kind"]) => void;

const ToastContext = createContext<Notify | null>(null);
let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);
  const notify = useCallback<Notify>(
    (message, kind = "success") => {
      const id = nextId++;
      setToasts((current) => [...current.slice(-2), { id, kind, message }]);
      setTimeout(() => dismiss(id), kind === "error" ? 9000 : 4500);
    },
    [dismiss],
  );
  const value = useMemo(() => notify, [notify]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-[60] flex flex-col items-end gap-2"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role={toast.kind === "error" ? "alert" : "status"}
            className={cn(
              "pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-card border bg-surface p-3 text-sm shadow-lg",
              toast.kind === "error" ? "border-danger" : "border-brand",
            )}
          >
            {toast.kind === "error" ? (
              <CircleAlert className="mt-0.5 size-4 text-danger" aria-hidden />
            ) : (
              <CircleCheck className="mt-0.5 size-4 text-brand" aria-hidden />
            )}
            <p className="flex-1">{toast.message}</p>
            <button type="button" aria-label="Dismiss" onClick={() => dismiss(toast.id)}>
              <X className="size-4 text-muted" aria-hidden />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): Notify {
  const notify = useContext(ToastContext);
  if (!notify) throw new Error("useToast needs a ToastProvider");
  return notify;
}
