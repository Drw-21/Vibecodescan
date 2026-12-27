import { addDays } from "./dates";

export const PERIODS = {
  today: "Today",
  yesterday: "Yesterday",
  week: "Last 7 days",
  month: "This month",
  last_month: "Last month",
  quarter: "Last 90 days",
  year: "This year",
  custom: "Choose dates",
} as const;
export type PeriodName = keyof typeof PERIODS;

/** The first and last day of a named period, given today's date (YYYY-MM-DD). */
export function datesOf(name: Exclude<PeriodName, "custom">, today: string) {
  const firstOfMonth = `${today.slice(0, 7)}-01`;
  const endOfLastMonth = addDays(firstOfMonth, -1);
  switch (name) {
    case "today":
      return { since: today, until: today };
    case "yesterday":
      return { since: addDays(today, -1), until: addDays(today, -1) };
    case "week":
      return { since: addDays(today, -6), until: today };
    case "month":
      return { since: firstOfMonth, until: today };
    case "last_month":
      return { since: `${endOfLastMonth.slice(0, 7)}-01`, until: endOfLastMonth };
    case "quarter":
      return { since: addDays(today, -89), until: today };
    case "year":
      return { since: `${today.slice(0, 4)}-01-01`, until: today };
  }
}
