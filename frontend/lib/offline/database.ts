import Dexie, { type Table } from "dexie";
import type { OrgBody, OrgResult } from "@/lib/api";

export type OfflineItem = OrgResult<"get", "/sync/items">["items"][number];
export type Sale = OrgResult<"get", "/sales/{sale_id}">;

export interface StoredItem {
  /** Organization and branch. */
  scope: string;
  id: string;
  /** Everything the item can be found by, in small letters. */
  text: string;
  item: OfflineItem;
}

/** A sale made without a connection. It stays here until the server has accepted it. */
export interface QueuedSale {
  key: string;
  organizationId: string;
  branchId: string;
  shiftId: string;
  userId: string;
  userName: string;
  createdAt: number;
  body: Omit<OrgBody<"post", "/sync/sales">, "sent_at">;
  /** In the smallest unit, to lower the stock shown until the server knows. */
  units: { variantId: string; units: string }[];
  receipt: Sale;
  status: "waiting" | "problem" | "sent";
  message?: string;
  sentAt?: number;
  /** The number the server gave, if it differs from the printed one. */
  savedAs?: string;
}

class OfflineDatabase extends Dexie {
  items!: Table<StoredItem, [string, string]>;
  sales!: Table<QueuedSale, string>;
  /** Answers the till needs to start without a connection, and when items were loaded. */
  kept!: Table<{ key: string; value: unknown; savedAt: number }, string>;

  constructor() {
    super("businessos");
    this.version(1).stores({
      items: "[scope+id], scope",
      sales: "key, organizationId, status",
      kept: "key",
    });
  }
}

export const database = new OfflineDatabase();
