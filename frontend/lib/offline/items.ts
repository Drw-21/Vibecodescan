import { callOrg } from "@/lib/api";
import { fixed, multiply, toText, type Fixed } from "@/lib/money";
import { database, type OfflineItem, type StoredItem } from "./database";

const FULL_AFTER_MS = 24 * 60 * 60 * 1000;
const MOST_SHOWN = 40;

interface Loaded {
  asOf: string;
  fullAt: number;
}

const scopeOf = (organizationId: string, branchId: string) => `${organizationId}:${branchId}`;

function store(scope: string, item: OfflineItem): StoredItem {
  const text = [item.label, item.pack_name, item.barcode, item.sku].filter(Boolean).join(" ");
  return { scope, id: item.id, text: text.toLowerCase(), item };
}

/** Brings the items on this device up to date: everything once a day, and otherwise changes. */
export async function downloadItems(organizationId: string, branchId: string): Promise<void> {
  const scope = scopeOf(organizationId, branchId);
  const meta = `items:${scope}`;
  const loaded = (await database.kept.get(meta))?.value as Loaded | undefined;
  const full = !loaded || Date.now() - loaded.fullAt > FULL_AFTER_MS;
  const found: OfflineItem[] = [];
  let asOf: string | undefined;
  let cursor: string | null = null;
  do {
    const page: Awaited<ReturnType<typeof load>> = await load(cursor);
    found.push(...page.items);
    asOf ??= page.as_of;
    cursor = page.next_cursor;
  } while (cursor);

  function load(after: string | null) {
    return callOrg("get", organizationId, "/sync/items", {
      query: { branch_id: branchId, since: full ? undefined : loaded.asOf, cursor: after },
    });
  }

  await database.transaction("rw", database.items, database.kept, async () => {
    if (full) await database.items.where("scope").equals(scope).delete();
    const gone = found.filter((item) => !item.is_active);
    await database.items.bulkDelete(gone.map((item): [string, string] => [scope, item.id]));
    await database.items.bulkPut(
      found.filter((item) => item.is_active).map((item) => store(scope, item)),
    );
    const value: Loaded = { asOf: asOf ?? "", fullAt: full ? Date.now() : loaded.fullAt };
    await database.kept.put({ key: meta, value, savedAt: Date.now() });
  });
}

const pageKey = (organizationId: string) => `page:${organizationId}`;

/** Remembers that the till's page and scripts are stored, so it opens without a connection. */
export async function rememberPage(organizationId: string): Promise<void> {
  await database.kept.put({ key: pageKey(organizationId), value: true, savedAt: Date.now() });
}

/** When the items were last brought up to date, or null if this device cannot sell offline. */
export async function readySince(organizationId: string, branchId: string): Promise<number | null> {
  const [page, items] = await database.kept.bulkGet([
    pageKey(organizationId),
    `items:${scopeOf(organizationId, branchId)}`,
  ]);
  return page && items ? items.savedAt : null;
}

/** Items on this device. Sales that are waiting to be sent are already taken off the stock. */
export async function searchItems(
  organizationId: string,
  branchId: string,
  search: string,
): Promise<OfflineItem[]> {
  const scope = scopeOf(organizationId, branchId);
  const term = search.trim().toLowerCase();
  const words = term.split(/\s+/).filter(Boolean);
  const matches = await database.items
    .where("scope")
    .equals(scope)
    .filter((row) => words.every((word) => row.text.includes(word)))
    .toArray();
  const exact = ({ item }: StoredItem) =>
    item.barcode?.toLowerCase() === term || item.sku?.toLowerCase() === term ? 0 : 1;
  matches.sort((a, b) => exact(a) - exact(b) || a.item.label.localeCompare(b.item.label));

  const sold = new Map<string, Fixed>();
  await database.sales
    .where("organizationId")
    .equals(organizationId)
    .filter((sale) => sale.branchId === branchId && sale.status !== "sent")
    .each((sale) => {
      for (const line of sale.units) {
        sold.set(line.variantId, (sold.get(line.variantId) ?? 0n) + fixed(line.units));
      }
    });
  return matches.slice(0, MOST_SHOWN).map(({ item }) => ({
    ...item,
    sellable: toText(fixed(item.sellable) - (sold.get(item.variant_id) ?? 0n)),
  }));
}

/** Whether any of these needs a prescription or a pharmacist, as far as this device knows. */
export async function anyRestricted(
  organizationId: string,
  branchId: string,
  ids: string[],
): Promise<boolean> {
  const scope = scopeOf(organizationId, branchId);
  const rows = await database.items.bulkGet(ids.map((id): [string, string] => [scope, id]));
  return rows.some((row) => row?.item.is_restricted);
}

export const unitsOf = (quantity: string, units: string) =>
  toText(multiply(fixed(quantity), fixed(units)));
