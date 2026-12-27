import { ApiError, callOrg, isUnreachable } from "@/lib/api";
import { database, type QueuedSale } from "./database";

const KEEP_SENT_MS = 7 * 24 * 60 * 60 * 1000;

/** For receipts made without a connection. The random end keeps two devices apart. */
export function offlineNumber(branchCode: string, tillCode: string, now = new Date()): string {
  const digits = now.toISOString().replace(/\D/g, "").slice(2, 14);
  const letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const random = crypto.getRandomValues(new Uint8Array(4));
  const end = Array.from(random, (value) => letters[value % letters.length]).join("");
  return `${branchCode}-${tillCode}-OFF-${digits.slice(0, 6)}-${digits.slice(6)}-${end}`;
}

/** Saves a sale on this device. If this fails the sale must not be shown as finished. */
export async function queueSale(sale: Omit<QueuedSale, "status">): Promise<void> {
  await database.sales.add({ ...sale, status: "waiting" });
}

/** Sales the server does not have yet. */
export const unsent = (organizationId?: string) =>
  database.sales
    .where("status")
    .anyOf("waiting", "problem")
    .filter((sale) => !organizationId || sale.organizationId === organizationId);

/**
 * Sends waiting sales, oldest first, from one tab at a time. Each sale keeps its own key, so
 * sending it again after a lost answer never makes a second sale.
 */
export async function sendSales(
  organizationId: string,
  userId: string,
  maySendForOthers: boolean,
): Promise<number> {
  const send = async () => {
    const waiting = await database.sales
      .where({ organizationId, status: "waiting" })
      .filter((sale) => sale.userId === userId || maySendForOthers)
      .sortBy("createdAt");
    let sent = 0;
    for (const sale of waiting) {
      try {
        const result = await callOrg("post", organizationId, "/sync/sales", {
          key: sale.key,
          body: { ...sale.body, sent_at: new Date().toISOString() },
        });
        await database.sales.update(sale.key, {
          status: "sent",
          sentAt: Date.now(),
          message: undefined,
          savedAs: result.number === sale.body.number ? undefined : result.number,
        });
        sent += 1;
      } catch (error) {
        const message = error instanceof Error ? error.message : "It was not sent.";
        // The server understood and refused, so the same request will not work later either.
        const refused =
          error instanceof ApiError &&
          !isUnreachable(error) &&
          error.status < 500 &&
          ![401, 408, 429].includes(error.status) &&
          error.code !== "csrf_failed";
        await database.sales.update(sale.key, {
          message,
          ...(refused ? { status: "problem" as const } : {}),
        });
        // A fault with one sale must not hold up the others. Without an answer, or when the
        // person has to sign in again, the rest would fail in the same way.
        const fault = error instanceof ApiError && error.status === 500;
        if (!refused && !fault) break;
      }
    }
    await database.sales
      .where("status")
      .equals("sent")
      .filter((sale) => (sale.sentAt ?? 0) < Date.now() - KEEP_SENT_MS)
      .delete();
    return sent;
  };
  if (!("locks" in navigator)) return send();
  return navigator.locks.request("businessos-send", { ifAvailable: true }, async (lock) =>
    lock ? send() : 0,
  );
}

/** Lets a refused sale be tried again, for example after a permission was given. */
export async function tryAgain(organizationId: string): Promise<void> {
  await database.sales
    .where({ organizationId, status: "problem" })
    .modify({ status: "waiting", message: undefined });
}
