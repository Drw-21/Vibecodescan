import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, call, callOrg, isTemporary, NetworkError, setCsrfToken } from "@/lib/api";
import { safeReturnPath } from "@/features/account/login-form";
import { amount, optionalAmount, percent } from "@/lib/validation";

const respond = (status: number, body: unknown) =>
  vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe("API client", () => {
  it("fills in paths and queries, and sends the security token only with changes", async () => {
    const fetch = respond(200, {});
    vi.stubGlobal("fetch", fetch);
    setCsrfToken("token-1");
    await callOrg("get", "org-1", "/audit-log", { query: { limit: 5, cursor: null } });
    await call("post", "/api/v1/things", { body: { a: 1 }, key: "k1" });
    const [first, second] = fetch.mock.calls;
    expect(first?.[0]).toBe("/api/v1/organizations/org-1/audit-log?limit=5");
    expect(first?.[1]?.headers).not.toHaveProperty("X-CSRF-Token");
    expect(second?.[1]?.headers).toMatchObject({
      "X-CSRF-Token": "token-1",
      "Idempotency-Key": "k1",
    });
  });
  it("turns problems into readable errors", async () => {
    vi.stubGlobal("fetch", respond(409, { title: "Not enough stock", code: "insufficient_stock" }));
    const error = await call("post", "/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ message: "Not enough stock", code: "insufficient_stock" });
    expect(isTemporary(error)).toBe(false);
  });
  it("tells a lost connection apart from a refusal", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
    const error = await call("get", "/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(NetworkError);
    expect(isTemporary(error)).toBe(true);
  });
});

describe("safety of typed values", () => {
  it("never sends people to another site after signing in", () => {
    expect(safeReturnPath("/o/1/dashboard")).toBe("/o/1/dashboard");
    for (const bad of ["//evil.example", "/\\evil.example", "https://evil.example", null]) {
      expect(safeReturnPath(bad)).toBe("/");
    }
  });
  it("accepts separators and refuses nonsense", () => {
    expect(amount.parse("1,500")).toBe("1500");
    expect(amount.safeParse("-5").success).toBe(false);
    expect(amount.safeParse("abc").success).toBe(false);
    expect(percent.safeParse("101").success).toBe(false);
    expect(optionalAmount.parse("")).toBeNull();
  });
});
