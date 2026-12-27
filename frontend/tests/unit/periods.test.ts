import { describe, expect, it } from "vitest";
import { fromLocalInput, toLocalInput } from "@/lib/dates";
import { datesOf } from "@/lib/periods";

describe("periods", () => {
  it("knows the length of each month", () => {
    expect(datesOf("last_month", "2028-03-31")).toEqual({
      since: "2028-02-01",
      until: "2028-02-29",
    });
    expect(datesOf("last_month", "2027-01-05").since).toBe("2026-12-01");
  });
  it("counts today in the last 7 days", () => {
    expect(datesOf("week", "2027-01-03")).toEqual({ since: "2026-12-28", until: "2027-01-03" });
  });
});

describe("times typed by a person", () => {
  it("are in the business's time zone", () => {
    expect(toLocalInput("2027-01-01T22:30:00Z", "Africa/Kampala")).toBe("2027-01-02T01:30");
    expect(fromLocalInput("2027-01-02T01:30", "Africa/Kampala")).toBe("2027-01-01T22:30:00.000Z");
  });
});
