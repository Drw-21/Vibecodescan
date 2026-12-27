import type { ReactNode } from "react";

export default function AccountLayout({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center px-5 py-10">
      <p className="mb-6 text-lg font-bold tracking-tight text-brand">BusinessOS</p>
      <div className="rounded-card border border-line bg-surface p-6">{children}</div>
    </main>
  );
}
