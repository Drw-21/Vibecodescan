"use client";

import { useState } from "react";
import { controlClass } from "@/components/ui/field";
import { useOrganization } from "@/hooks/use-organization";
import { cn } from "@/lib/cn";
import { today } from "@/lib/dates";
import { datesOf, PERIODS, type PeriodName } from "@/lib/periods";

export function usePeriod(initial: Exclude<PeriodName, "custom">) {
  const { settings } = useOrganization();
  const day = today(settings.timezone);
  const [name, setName] = useState<PeriodName>(initial);
  const [custom, setCustom] = useState(() => datesOf(initial, day));
  const dates = name === "custom" ? custom : datesOf(name, day);
  return {
    dates,
    isValid: dates.since !== "" && dates.until !== "" && dates.since <= dates.until,
    props: {
      name,
      dates,
      onName: (next: PeriodName) => {
        setCustom(dates);
        setName(next);
      },
      onDates: setCustom,
    },
  };
}

export function PeriodPicker({
  name,
  dates,
  onName,
  onDates,
}: ReturnType<typeof usePeriod>["props"]) {
  const className = cn(controlClass, "w-auto");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select
        aria-label="Period"
        className={className}
        value={name}
        onChange={(event) => onName(event.target.value as PeriodName)}
      >
        {Object.entries(PERIODS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      {name === "custom" && (
        <>
          <input
            type="date"
            aria-label="From"
            className={className}
            value={dates.since}
            onChange={(event) => onDates({ ...dates, since: event.target.value })}
          />
          <input
            type="date"
            aria-label="To"
            className={className}
            value={dates.until}
            onChange={(event) => onDates({ ...dates, until: event.target.value })}
          />
        </>
      )}
    </div>
  );
}
