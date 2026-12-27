import { Search } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";
import { controlClass } from "./field";

export function SearchBox({
  label,
  onText,
  className,
  ...props
}: Omit<ComponentProps<"input">, "onChange"> & { label: string; onText: (text: string) => void }) {
  return (
    <div className={cn("relative w-full max-w-sm", className)}>
      <Search
        className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted"
        aria-hidden
      />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        autoComplete="off"
        className={cn(controlClass, "pl-9")}
        onChange={(event) => onText(event.target.value)}
        {...props}
      />
    </div>
  );
}
