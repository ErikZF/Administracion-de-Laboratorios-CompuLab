/**
 * Pure date/time helpers. All calendar math is done on ISO strings in UTC so
 * results never depend on the browser's time zone: the backend clock
 * (`StateSnapshotResponse.clock`) is the single source of truth for "now".
 */

export type IsoWeek = [number, number];

export function toMinutes(hhmm: string | null | undefined): number {
  if (!hhmm) return NaN;
  const [h, m] = hhmm.slice(0, 5).split(":").map(Number);
  return h * 60 + m;
}

export function fromMinutes(total: number): string {
  const h = Math.floor(total / 60);
  const m = total % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function parseIso(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function toIso(dt: Date): string {
  return dt.toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  const dt = parseIso(iso);
  dt.setUTCDate(dt.getUTCDate() + days);
  return toIso(dt);
}

/** 0 = Monday … 6 = Sunday (same convention as the backend). */
export function weekdayIndex(iso: string): number {
  return (parseIso(iso).getUTCDay() + 6) % 7;
}

export function isWeekend(iso: string): boolean {
  return weekdayIndex(iso) >= 5;
}

export function weekStart(iso: string): string {
  return addDays(iso, -weekdayIndex(iso));
}

export function isoWeekOf(iso: string): IsoWeek {
  const dt = parseIso(iso);
  const day = (dt.getUTCDay() + 6) % 7;
  dt.setUTCDate(dt.getUTCDate() - day + 3);
  const isoYear = dt.getUTCFullYear();
  const firstThursday = new Date(Date.UTC(isoYear, 0, 4));
  const firstDay = (firstThursday.getUTCDay() + 6) % 7;
  firstThursday.setUTCDate(firstThursday.getUTCDate() - firstDay + 3);
  const week = 1 + Math.round((dt.getTime() - firstThursday.getTime()) / (7 * 864e5));
  return [isoYear, week];
}

export function sameWeek(a: IsoWeek | number[], b: IsoWeek | number[]): boolean {
  return a[0] === b[0] && a[1] === b[1];
}

export function overlaps(aStart: number, aEnd: number, bStart: number, bEnd: number): boolean {
  return aStart < bEnd && bStart < aEnd;
}

/** Splits "YYYY-MM-DDTHH:MM[:SS]" into date and minutes since midnight. */
export function splitDateTime(value: string): { date: string; minutes: number } {
  const [date, time = "00:00"] = value.split("T");
  return { date, minutes: toMinutes(time) };
}

/** Minutes between two ISO datetimes (b - a). */
export function diffMinutes(a: string, b: string): number {
  const pa = splitDateTime(a);
  const pb = splitDateTime(b);
  const days = Math.round((parseIso(pb.date).getTime() - parseIso(pa.date).getTime()) / 864e5);
  return days * 1440 + pb.minutes - pa.minutes;
}

export function compareDateTime(dateA: string, minA: number, dateB: string, minB: number): number {
  if (dateA !== dateB) return dateA < dateB ? -1 : 1;
  return minA - minB;
}

/** Returns [year, month] of the month before the given ISO date. */
export function previousMonth(iso: string): [number, number] {
  const [y, m] = iso.split("-").map(Number);
  return m === 1 ? [y - 1, 12] : [y, m - 1];
}

export function monthKey(year: number, month: number): string {
  return `${year}-${String(month).padStart(2, "0")}`;
}

/** First day of the month after (year, month), as ISO date. */
export function firstDayAfterMonth(year: number, month: number): string {
  return month === 12 ? `${year + 1}-01-01` : monthKey(year, month + 1) + "-01";
}
