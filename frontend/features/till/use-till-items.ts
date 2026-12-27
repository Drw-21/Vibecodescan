import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect } from "react";
import { useOffline } from "@/hooks/use-offline";
import { useOrganization } from "@/hooks/use-organization";
import { callOrg, isUnreachable, NetworkError } from "@/lib/api";
import { isOffline } from "@/lib/connection";
import { database } from "@/lib/offline/database";
import { downloadItems, rememberPage, searchItems } from "@/lib/offline/items";
import type { TillItem } from "./cart";

const REFRESH_MS = 10 * 60_000;
/** Shorter than usual, so a till with a broken connection soon uses its own list. */
const SEARCH_TIMEOUT_MS = 6000;

/** Finds items on the server, or on this device when there is no connection. */
export function useTillItems(search: string) {
  const { id, branch } = useOrganization();
  const offline = useOffline();
  const find = useCallback(
    async (text: string, limit?: number, signal?: AbortSignal): Promise<TillItem[]> => {
      const local = async () => {
        const items = await searchItems(id, branch.id, text);
        if (items.length === 0 && (await database.items.count()) === 0) throw new NetworkError();
        return items.slice(0, limit);
      };
      if (isOffline()) return local();
      try {
        const query = { branch_id: branch.id, search: text, limit };
        const options = { query, signal, timeout: SEARCH_TIMEOUT_MS };
        return (await callOrg("get", id, "/till/items", options)).items;
      } catch (error) {
        if (isUnreachable(error)) return local();
        throw error;
      }
    },
    [branch.id, id],
  );
  const items = useQuery({
    queryKey: ["organization", id, "/till/items", branch.id, search, offline],
    queryFn: ({ signal }) => find(search, undefined, signal),
    placeholderData: (previous) => previous,
  });
  return { items, find };
}

/** Prepares this device to sell without a connection, and keeps its item list up to date. */
export function useOfflinePreparation() {
  const { id, branch } = useOrganization();
  const offline = useOffline();
  useEffect(() => {
    if (offline) return;
    const refresh = () => void downloadItems(id, branch.id).catch(() => undefined);
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [offline, id, branch.id]);

  useEffect(() => {
    if (!("serviceWorker" in navigator) || process.env.NODE_ENV !== "production") return;
    // Asks the browser not to remove unsent sales when the disk is nearly full.
    void navigator.storage?.persist?.().catch(() => false);
    const listen = (event: MessageEvent<{ type?: string }>) => {
      if (event.data.type === "prepared") void rememberPage(id).catch(() => undefined);
    };
    navigator.serviceWorker.addEventListener("message", listen);
    const prepare = async () => {
      await navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" });
      const registration = await navigator.serviceWorker.ready;
      const loaded = performance
        .getEntriesByType("resource")
        .map((entry) => entry.name)
        .filter((name) => name.includes("/_next/static/"));
      registration.active?.postMessage({ type: "prepare", url: location.pathname, loaded });
    };
    void prepare().catch(() => undefined);
    return () => navigator.serviceWorker.removeEventListener("message", listen);
  }, [id]);
}
