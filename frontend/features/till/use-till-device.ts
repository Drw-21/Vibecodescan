import { useState } from "react";
import { useOrganization, useOrgGet } from "@/hooks/use-organization";

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** This computer or phone remembers which till of the branch it is. */
export function useTillDevice() {
  const { id, branch } = useOrganization();
  const key = `businessos.till.${id}.${branch.id}`;
  const [chosen, setChosen] = useState<{ key: string; device: string } | null>(null);
  const query = useOrgGet("/devices");
  const devices = query.data?.filter((item) => item.branch_id === branch.id && item.is_active);
  const wanted = chosen?.key === key ? chosen.device : stored(key);
  return {
    query,
    devices,
    device: devices?.find((item) => item.id === wanted) ?? devices?.[0],
    choose: (deviceId: string) => {
      setChosen({ key, device: deviceId });
      try {
        localStorage.setItem(key, deviceId);
      } catch {
        // The choice still applies until the page is closed.
      }
    },
  };
}
