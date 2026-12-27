import { describe, expect, it } from "vitest";
import { readImport } from "@/features/products/import-rows";
import { parseCsv, toCsv } from "@/lib/csv";

describe("spreadsheet files", () => {
  it("reads quotes, line breaks and semicolons", () => {
    expect(parseCsv('a,b\r\n"x, ""y""","1\n2"\r\n\r\n')).toEqual([
      ["a", "b"],
      ['x, "y"', "1\n2"],
    ]);
    expect(parseCsv("\uFEFFname;price\nSoap;2500")).toEqual([
      ["name", "price"],
      ["Soap", "2500"],
    ]);
  });
  it("makes formulas harmless but keeps negative numbers", () => {
    expect(toCsv([["=1+1", "-5", "@x", "a,b"]])).toBe(`'=1+1,-5,'@x,"a,b"`);
  });
  it("reads products and names every problem", () => {
    const good = readImport('Name,Price,Opening quantity,Unit cost\nSoap,"2,500",10,1800');
    expect(good.problems).toEqual([]);
    expect(good.rows).toEqual([
      { name: "Soap", price: "2500", opening_quantity: "10", unit_cost: "1800" },
    ]);
    const bad = readImport("name,price,opening_quantity,expiry_date\n,abc,5,30/06/2027");
    expect(bad.problems).toHaveLength(4);
    expect(readImport("name\nSoap").problems).toEqual(["The column “price” is missing."]);
  });
});
