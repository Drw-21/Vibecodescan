import { useOrgGet } from "@/hooks/use-organization";
import { useTillDevice } from "./use-till-device";

/** The open shift of this till, which cash taken or given back belongs to. */
export function useOpenShift() {
  const { device } = useTillDevice();
  const shift = useOrgGet(
    "/devices/{device_id}/shift",
    { path: { device_id: device?.id ?? "" } },
    { enabled: device !== undefined },
  );
  return shift.data ?? null;
}
