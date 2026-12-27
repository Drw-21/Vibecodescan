import { useSyncExternalStore } from "react";
import { isOffline, watchConnection } from "@/lib/connection";

export const useOffline = () => useSyncExternalStore(watchConnection, isOffline, () => false);
