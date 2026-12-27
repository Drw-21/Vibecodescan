import { useSyncExternalStore } from "react";

const subscribe = (notify: () => void) => {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
};

/** Reads a secret from the part of a link after "#", which browsers never send to servers. */
export function useLinkToken(): string | null {
  const hash = useSyncExternalStore(
    subscribe,
    () => window.location.hash,
    () => "",
  );
  return new URLSearchParams(hash.slice(1)).get("token");
}
