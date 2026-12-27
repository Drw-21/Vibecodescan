import { useState } from "react";

/** One key for the life of a form, so sending it twice has the effect of sending it once. */
export function useOnceKey(): string {
  const [key] = useState(() => crypto.randomUUID());
  return key;
}
