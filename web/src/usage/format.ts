/** Figures as people read them. */

export const count = (value: number): string => value.toLocaleString();

export const tokens = (value: number | null): string =>
  value === null ? "unknown" : count(value);

export function duration(seconds: number): string {
  if (seconds < 60) return `${count(Math.round(seconds * 10) / 10)} s`;
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  if (minutes < 60) return `${minutes} min ${whole % 60} s`;
  return `${count(Math.floor(minutes / 60))} h ${minutes % 60} min`;
}

const UNITS = ["bytes", "KB", "MB", "GB", "TB"];

/** In steps of 1024, as Windows Explorer counts. */
export function bytes(value: number): string {
  let amount = value;
  let unit = 0;
  while (amount >= 1024 && unit < UNITS.length - 1) {
    amount /= 1024;
    unit += 1;
  }
  return `${amount.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${UNITS[unit]}`;
}

/** The name of a `YYYY-MM` month of UTC. */
export function monthName(month: string): string {
  return new Date(`${month}-01T00:00:00Z`).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}
