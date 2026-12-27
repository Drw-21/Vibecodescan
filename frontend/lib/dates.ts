/** Dates are stored in UTC and shown in the business's own time zone. */
export function formatDateTime(value: string, timeZone: string, locale = "en-UG"): string {
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone,
  }).format(new Date(value));
}

/** For plain calendar dates such as an expiry date, which have no time zone. */
export function formatDate(value: string | null | undefined, locale = "en-UG"): string {
  if (!value) return "–";
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" }).format(
    new Date(`${value.slice(0, 10)}T00:00:00Z`),
  );
}

/** Today's date (YYYY-MM-DD) where the business is. */
export function today(timeZone: string, now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(now);
}

export function addDays(date: string, days: number): string {
  const value = new Date(`${date}T00:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}

/** A moment as the text a date-and-time box needs, in the business's time zone. */
export function toLocalInput(value: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    dateStyle: "short",
    timeStyle: "short",
    hourCycle: "h23",
  }).format(new Date(value));
  return parts.replace(", ", "T");
}

/** The opposite: what someone typed in the business's time zone, as a moment in UTC. */
export function fromLocalInput(text: string, timeZone: string): string {
  const asUtc = Date.parse(`${text}:00Z`);
  const shown = Date.parse(`${toLocalInput(new Date(asUtc).toISOString(), timeZone)}:00Z`);
  return new Date(asUtc - (shown - asUtc)).toISOString();
}
