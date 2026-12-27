import type { OrgBody } from "@/lib/api";
import { parseCsv } from "@/lib/csv";
import { isNumber } from "@/lib/money";

export type ImportRow = OrgBody<"post", "/products/import">["rows"][number];
type Column = keyof ImportRow;

export const COLUMNS: { name: Column; example: string }[] = [
  { name: "name", example: "Paracetamol" },
  { name: "variant", example: "500mg" },
  { name: "category", example: "Pain relief" },
  { name: "brand", example: "" },
  { name: "sku", example: "PARA500" },
  { name: "barcode", example: "" },
  { name: "unit", example: "tablet" },
  { name: "price", example: "100" },
  { name: "reorder_level", example: "200" },
  { name: "opening_quantity", example: "1000" },
  { name: "unit_cost", example: "55" },
  { name: "batch_number", example: "B1234" },
  { name: "expiry_date", example: "2027-06-30" },
];
const NUMBERS: Column[] = ["price", "reorder_level", "opening_quantity", "unit_cost"];

export interface ReadResult {
  rows: ImportRow[];
  problems: string[];
}

/** Turns a spreadsheet into rows, and lists every problem with its line number. */
export function readImport(text: string): ReadResult {
  const [header, ...lines] = parseCsv(text);
  if (!header) return { rows: [], problems: ["The file is empty."] };
  const names = header.map((name) => name.toLowerCase().replace(/[\s-]+/g, "_"));
  const problems = ["name", "price"]
    .filter((name) => !names.includes(name))
    .map((name) => `The column “${name}” is missing.`);
  if (problems.length > 0) return { rows: [], problems };
  const rows = lines.map((cells, index) => {
    const line = `Line ${index + 2}`;
    const row: Partial<Record<Column, string>> = {};
    for (const { name } of COLUMNS) {
      const value = cells[names.indexOf(name)] ?? "";
      if (!value) continue;
      if (NUMBERS.includes(name)) {
        const number = value.replace(/[,\s]/g, "");
        if (!isNumber(number)) problems.push(`${line}: “${value}” is not a number (${name}).`);
        row[name] = number;
      } else if (name === "expiry_date") {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) {
          problems.push(`${line}: write the expiry date as YEAR-MONTH-DAY, like 2027-06-30.`);
        }
        row[name] = value;
      } else row[name] = value;
    }
    if (!row.name) problems.push(`${line}: the name is missing.`);
    if (!row.price) problems.push(`${line}: the price is missing.`);
    if (row.opening_quantity && !row.unit_cost) {
      problems.push(`${line}: enter what one unit cost, so your stock value is right.`);
    }
    return row as ImportRow;
  });
  if (rows.length === 0) problems.push("The file has no products.");
  return { rows, problems };
}
