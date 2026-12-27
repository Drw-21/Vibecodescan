import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { offlineProblem } from "@/features/till/offline-sale";
import { ApiError, NetworkError } from "@/lib/api";
import { database, type OfflineItem, type QueuedSale } from "@/lib/offline/database";
import { downloadItems, searchItems } from "@/lib/offline/items";
import { forgetKept, kept } from "@/lib/offline/kept";
import { offlineNumber, sendSales, tryAgain, unsent } from "@/lib/offline/sales";

const item = (id: string, label: string, more: Partial<OfflineItem> = {}) =>
  ({
    id,
    variant_id: `v-${id}`,
    label,
    pack_name: "piece",
    barcode: null,
    sku: null,
    units: "1",
    price: "2500",
    sellable: "10",
    is_active: true,
    is_restricted: false,
    ...more,
  }) as OfflineItem;

const sale = (key: string, more: Partial<QueuedSale> = {}) =>
  ({
    key,
    organizationId: "org",
    branchId: "branch",
    shiftId: "shift",
    userId: "me",
    userName: "Me",
    createdAt: Number(key),
    units: [{ variantId: "v-1", units: "2" }],
    body: { number: `N${key}` },
    status: "waiting",
    ...more,
  }) as QueuedSale;

/** Answers each request in turn. */
const server = (...answers: (object | number | "lost")[]) => {
  const calls: { url: string; key: string | null }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, key: new Headers(init.headers).get("Idempotency-Key") });
    const answer = answers.shift();
    if (answer === undefined || answer === "lost") throw new TypeError("Failed to fetch");
    return typeof answer === "number"
      ? Response.json({ title: "Refused", code: "x" }, { status: answer })
      : Response.json(answer);
  });
  return calls;
};

beforeEach(() =>
  Promise.all([database.items.clear(), database.sales.clear(), database.kept.clear()]),
);
afterEach(() => vi.unstubAllGlobals());

const page = (...items: OfflineItem[]) => ({
  items,
  next_cursor: null,
  as_of: "2026-01-01T00:00:00Z",
});

describe("items on this device", () => {
  it("downloads every page, then only changes", async () => {
    const calls = server(
      { ...page(item("1", "Soap")), next_cursor: "1" },
      page(item("2", "Sugar")),
      page(item("1", "Soap", { is_active: false }), item("2", "Sugar", { price: "3000" })),
    );
    await downloadItems("org", "branch");
    expect(calls[1]?.url).toContain("cursor=1");
    expect(await searchItems("org", "branch", "")).toHaveLength(2);
    await downloadItems("org", "branch");
    expect(calls[2]?.url).toContain("since=2026");
    const left = await searchItems("org", "branch", "");
    expect(left.map((row) => [row.label, row.price])).toEqual([["Sugar", "3000"]]);
  });

  it("keeps the old list when a download breaks halfway", async () => {
    server(page(item("1", "Soap")), { ...page(item("1", "Changed")), next_cursor: "1" }, "lost");
    await downloadItems("org", "branch");
    await expect(downloadItems("org", "branch")).rejects.toBeInstanceOf(NetworkError);
    expect((await searchItems("org", "branch", ""))[0]?.label).toBe("Soap");
  });

  it("finds by words and puts an exact barcode first", async () => {
    server(page(item("1", "Blue Soap 5012"), item("2", "Zinc", { barcode: "5012" })));
    await downloadItems("org", "branch");
    expect((await searchItems("org", "branch", "soap blue"))[0]?.id).toBe("1");
    expect((await searchItems("org", "branch", "5012"))[0]?.id).toBe("2");
    expect(await searchItems("org", "other branch", "")).toEqual([]);
  });

  it("takes unsent sales off the stock", async () => {
    server(page(item("1", "Soap")));
    await downloadItems("org", "branch");
    await database.sales.bulkAdd([sale("1"), sale("2", { status: "sent" })]);
    expect((await searchItems("org", "branch", ""))[0]?.sellable).toBe("8");
  });
});

describe("sending sales", () => {
  it("sends oldest first and stops when the connection breaks", async () => {
    await database.sales.bulkAdd([sale("2"), sale("1"), sale("3")]);
    const calls = server({ number: "N1" }, "lost");
    expect(await sendSales("org", "me", false)).toBe(1);
    expect(calls.map((call) => call.key)).toEqual(["1", "2"]);
    expect(await unsent("org").count()).toBe(2);
  });

  it("keeps refused sales, goes on with the rest and can try again", async () => {
    await database.sales.bulkAdd([sale("1"), sale("2"), sale("3")]);
    server(422, 500, { number: "saved before" });
    expect(await sendSales("org", "me", false)).toBe(1);
    expect(await database.sales.get("1")).toMatchObject({ status: "problem", message: "Refused" });
    expect(await database.sales.get("2")).toMatchObject({ status: "waiting" });
    expect(await database.sales.get("3")).toMatchObject({ savedAs: "saved before" });
    await tryAgain("org");
    server({ number: "N1" }, { number: "N2" });
    expect(await sendSales("org", "me", false)).toBe(2);
  });

  it("sends another person's sales only for a manager", async () => {
    await database.sales.add(sale("1", { userId: "someone else" }));
    server({ number: "N1" });
    expect(await sendSales("org", "me", false)).toBe(0);
    expect(await sendSales("org", "me", true)).toBe(1);
  });

  it("never forgets unsent sales when signing out", async () => {
    await database.sales.bulkAdd([sale("1"), sale("2", { status: "sent" })]);
    await forgetKept();
    expect((await database.sales.toArray()).map((row) => row.key)).toEqual(["1"]);
  });
});

describe("kept answers", () => {
  it("are used only when the server cannot be reached", async () => {
    await kept("a", async () => "first");
    const fails = (error: Error) => kept("a", () => Promise.reject(error));
    expect(await fails(new NetworkError())).toBe("first");
    expect(await fails(new ApiError("Down", 503, "x"))).toBe("first");
    await expect(fails(new ApiError("No", 403, "x"))).rejects.toThrow("No");
  });
});

describe("what may be sold without a connection", () => {
  const settings = { offline_limit_hours: 72, cashier_discount_limit: "0.05" };
  const check = (more: object = {}, can = false, now?: number) =>
    offlineProblem(
      { settings, can: () => can } as never,
      {
        cart: { lines: [], discount: "0" },
        totals: { lines: [{ amount: 100_000_000n }], discount: 0n },
        paid: [{ method: "cash", amount: "100", reference: null }],
        restricted: false,
        ...more,
      } as never,
      now,
    );

  it("allows ordinary sales only", () => {
    expect(check()).toBeNull();
    expect(check({ restricted: true })).toMatch(/prescription/);
    expect(check({ paid: [{ method: "credit" }] })).toMatch(/Credit/);
    const large = { totals: { lines: [{ amount: 100_000_000n }], discount: 6_000_000n } };
    expect(check(large)).toMatch(/approval/);
    expect(check(large, true)).toBeNull();
  });

  it("stops after the time limit", () => {
    localStorage.setItem("businessos.last-contact", String(Date.now()));
    expect(check({}, false, Date.now() + 71 * 3_600_000)).toBeNull();
    expect(check({}, false, Date.now() + 73 * 3_600_000)).toMatch(/72 hours/);
  });

  it("makes receipt numbers the server accepts", () => {
    const number = offlineNumber("MAIN", "T1", new Date("2026-12-27T09:08:07Z"));
    expect(number).toMatch(/^MAIN-T1-OFF-261227-090807-[A-Z0-9]{4}$/);
  });
});
