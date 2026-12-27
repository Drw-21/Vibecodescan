"use client";

import { Card, PageHeader } from "@/components/ui/layout";
import { useOrganization } from "@/hooks/use-organization";

export function Overview() {
  const { settings, branch } = useOrganization();
  return (
    <>
      <PageHeader title={settings.name} description={`Working at ${branch.name}`} />
      <Card className="p-5 text-sm text-muted">
        Sales, stock and money figures appear here once those parts of the system are in use.
      </Card>
    </>
  );
}
