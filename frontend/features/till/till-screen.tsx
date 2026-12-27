"use client";

import { ErrorState, Loading } from "@/components/ui/feedback";
import { useOrgGet } from "@/hooks/use-organization";
import type { OrgResult } from "@/lib/api";
import { OpenTill } from "./open-till";
import { SellScreen } from "./sell-screen";
import { useTillDevice } from "./use-till-device";

export type Shift = NonNullable<OrgResult<"get", "/devices/{device_id}/shift">>;
export type Device = OrgResult<"get", "/devices">[number];

export function TillScreen() {
  const { query, devices, device, choose } = useTillDevice();
  const shift = useOrgGet(
    "/devices/{device_id}/shift",
    { path: { device_id: device?.id ?? "" } },
    { enabled: device !== undefined },
  );
  const failed = query.error ?? shift.error;
  if (failed && !shift.data) {
    return (
      <ErrorState
        error={failed}
        retry={() => {
          void query.refetch();
          if (device) void shift.refetch();
        }}
      />
    );
  }
  if (!devices || (device && shift.data === undefined)) return <Loading label="Opening the till" />;
  if (!device || !shift.data) {
    return <OpenTill devices={devices} device={device} onChoose={choose} />;
  }
  return <SellScreen key={shift.data.id} device={device} shift={shift.data} />;
}
