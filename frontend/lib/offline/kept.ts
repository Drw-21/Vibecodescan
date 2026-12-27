import { isUnreachable } from "@/lib/api";
import { database } from "./database";

/** Loads from the server and remembers the answer, which is used when there is no connection. */
export async function kept<T>(key: string, load: () => Promise<T>): Promise<T> {
  try {
    const value = await load();
    // Without storage, such as in a private window, the page still works with a connection.
    await database.kept.put({ key, value, savedAt: Date.now() }).catch(() => undefined);
    return value;
  } catch (error) {
    if (isUnreachable(error)) {
      const saved = await database.kept.get(key).catch(() => undefined);
      if (saved) return saved.value as T;
    }
    throw error;
  }
}

/** Removes everything except sales that still have to be sent. */
export async function forgetKept(): Promise<void> {
  try {
    await Promise.all([database.kept.clear(), database.items.clear()]);
    await database.sales.where("status").equals("sent").delete();
  } catch {
    // Nothing was stored.
  }
}
