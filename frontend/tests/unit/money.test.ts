import { describe, expect, it } from "vitest";
import {
  fixed,
  formatMoney,
  formatNumber,
  multiply,
  ratio,
  roundMoney,
  sum,
  toText,
} from "@/lib/money";

describe("exact money", () => {
  it("adds without floating-point errors", () => {
    expect(toText(sum([fixed("0.1"), fixed("0.2")]))).toBe("0.3");
  });
  it("rounds halves away from zero, like the server", () => {
    expect(toText(roundMoney(fixed("1000.5"), "UGX"))).toBe("1001");
    expect(toText(roundMoney(fixed("-1000.5"), "UGX"))).toBe("-1001");
    expect(toText(roundMoney(fixed("10.005"), "USD"))).toBe("10.01");
  });
  it("multiplies and divides", () => {
    expect(toText(multiply(fixed("2.5"), fixed("3000")))).toBe("7500");
    expect(toText(ratio(fixed(1), fixed(3)))).toBe("0.3333");
    expect(ratio(fixed(1), 0n)).toBe(0n);
  });
  it("shows amounts with separators", () => {
    expect(formatMoney("1234567.0000", "UGX")).toBe("UGX 1,234,567");
    expect(formatMoney("-1500.5", "USD")).toBe("USD -1,500.50");
    expect(formatNumber("12.5000")).toBe("12.5");
    expect(formatMoney(null, "UGX")).toBe("–");
  });
  it("refuses text that is not a number", () => {
    expect(() => fixed("12abc")).toThrow();
    expect(() => fixed("1e5")).toThrow();
  });
});
