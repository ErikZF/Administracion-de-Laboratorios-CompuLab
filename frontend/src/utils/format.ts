import type { Language } from "../i18n/translations";

const LOCALE: Record<Language, string> = { es: "es-CR", en: "en-US" };

function utcDate(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "lun 2 nov" / "Mon, Nov 2" */
export function formatDateShort(iso: string, lang: Language): string {
  const text = new Intl.DateTimeFormat(LOCALE[lang], {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(utcDate(iso));
  return capitalize(text.replace(/\./g, ""));
}

/** "lunes 2 de noviembre de 2026" / "Monday, November 2, 2026" */
export function formatDateLong(iso: string, lang: Language): string {
  const text = new Intl.DateTimeFormat(LOCALE[lang], {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(utcDate(iso));
  return capitalize(text);
}

/** "2 nov 2026" */
export function formatDateMedium(iso: string, lang: Language): string {
  return new Intl.DateTimeFormat(LOCALE[lang], {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  })
    .format(utcDate(iso))
    .replace(/\./g, "");
}

export function formatWeekdayShort(iso: string, lang: Language): string {
  return capitalize(
    new Intl.DateTimeFormat(LOCALE[lang], { weekday: "short", timeZone: "UTC" })
      .format(utcDate(iso))
      .replace(/\./g, "")
  );
}

export function formatDayOfMonth(iso: string): string {
  return String(Number(iso.slice(8, 10)));
}

/** "octubre de 2026" / "October 2026" */
export function formatMonth(year: number, month: number, lang: Language, midSentence = false): string {
  const text = new Intl.DateTimeFormat(LOCALE[lang], { month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(Date.UTC(year, month - 1, 1))
  );
  // Spanish month names are lowercase inside a sentence ("Cerrar octubre de 2026").
  if (midSentence) return text;
  return capitalize(
    new Intl.DateTimeFormat(LOCALE[lang], { month: "long", year: "numeric", timeZone: "UTC" }).format(
      new Date(Date.UTC(year, month - 1, 1))
    )
  );
}

/** "2 nov 2026, 08:30" from "2026-11-02T08:30" */
export function formatDateTime(value: string, lang: Language): string {
  const [date, time = ""] = value.split("T");
  return `${formatDateMedium(date, lang)}, ${time.slice(0, 5)}`;
}

export function formatHours(value: number, lang: Language): string {
  const num = new Intl.NumberFormat(LOCALE[lang], { maximumFractionDigits: 2 }).format(value);
  return `${num} h`;
}

export function formatNumber(value: number, lang: Language, digits = 0): string {
  return new Intl.NumberFormat(LOCALE[lang], {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

export function formatMoney(value: number, currency: string, lang: Language): string {
  try {
    return new Intl.NumberFormat(LOCALE[lang], {
      style: "currency",
      currency,
      currencyDisplay: "narrowSymbol",
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${currency} ${formatNumber(value, lang, 2)}`;
  }
}

/** Duration in minutes -> "1 h 30 min" / "45 min" / "2 h". */
export function formatDuration(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  if (h && m) return `${h} h ${m} min`;
  if (h) return `${h} h`;
  return `${m} min`;
}

export function formatTimeRange(start: string, end: string): string {
  return `${start.slice(0, 5)}–${end.slice(0, 5)}`;
}

/** Removes demo annotations in parentheses, e.g. "(Inactivo)", from person names. */
export function cleanName(fullName: string | null | undefined): string {
  return String(fullName ?? "")
    .replace(/\s*\([^)]*\)/g, "")
    .trim();
}

export function shortName(fullName: string | null | undefined): string {
  const parts = cleanName(fullName).split(/\s+/).filter(Boolean);
  if (parts.length <= 1) return parts[0] ?? "";
  return `${parts[0]} ${parts[1].charAt(0)}.`;
}

export function initials(fullName: string | null | undefined): string {
  const parts = cleanName(fullName).split(/\s+/).filter(Boolean);
  if (!parts.length) return "–";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

/** Station number shown on the floorplan: "C1-PC04" -> "04". */
export function stationNumber(code: string): string {
  const match = code.match(/(\d+)$/);
  return match ? match[1].padStart(2, "0") : code;
}

export function normalize(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}
