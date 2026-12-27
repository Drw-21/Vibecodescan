import type { ReactNode } from "react";
import { AppShell } from "@/features/shell/app-shell";

export default async function OrganizationLayout({
  params,
  children,
}: {
  params: Promise<{ organizationId: string }>;
  children: ReactNode;
}) {
  const { organizationId } = await params;
  return <AppShell organizationId={organizationId}>{children}</AppShell>;
}
