import { liveQuery } from "dexie";
import { useEffect, useState } from "react";

/** Follows data stored on this device. The query must be stable: wrap it in `useCallback`. */
export function useLive<T>(query: () => Promise<T>): T | undefined {
  const [value, setValue] = useState<T>();
  useEffect(() => {
    const watching = liveQuery(query).subscribe({ next: setValue, error: () => undefined });
    return () => watching.unsubscribe();
  }, [query]);
  return value;
}
