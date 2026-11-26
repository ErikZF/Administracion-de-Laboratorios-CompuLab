import { ApiError } from "../api/client";
import type { TranslateFn, TranslationKey } from "../i18n/translations";

/** Where the error happened; some backend codes mean different things per use case. */
export type ErrorContext = "shift" | "reservation" | "closure" | "attendance" | "machine" | "login" | "generic";

export interface FriendlyError {
  title: string;
  hint: string;
  /** Raw backend message, shown as secondary "technical detail" text. */
  detail?: string;
  code: string;
}

const TITLE_BY_CODE: Record<string, TranslationKey> = {
  NETWORK_ERROR: "err.NETWORK_ERROR.title",
  SERVER_ERROR: "err.SERVER_ERROR.title",
  AUTHENTICATION_FAILED: "err.AUTHENTICATION_FAILED.title",
  AUTHORIZATION_ERROR: "err.AUTHORIZATION_ERROR.title",
  WEEKLY_CAP_EXCEEDED: "err.WEEKLY_CAP_EXCEEDED.title",
  AVAILABILITY_REJECTED: "err.AVAILABILITY_REJECTED.title",
  INACTIVE_ASSISTANT: "err.INACTIVE_ASSISTANT.title",
  LAB_CLOSED: "err.LAB_CLOSED.title",
  MACHINE_UNAVAILABLE: "err.MACHINE_UNAVAILABLE.title",
  RESERVATION_LIMIT: "err.RESERVATION_LIMIT.title",
  MONTH_CLOSURE_ERROR: "err.MONTH_CLOSURE_ERROR.title",
  ATTENDANCE_ALREADY_OPEN: "err.ATTENDANCE_ALREADY_OPEN.title",
  ATTENDANCE_TOO_SHORT: "err.ATTENDANCE_TOO_SHORT.title",
  CLOCK_NOT_SIMULATED: "err.CLOCK_NOT_SIMULATED.title",
  NOT_FOUND: "err.NOT_FOUND.title",
};

const HINT_BY_CODE: Record<string, TranslationKey> = {
  NETWORK_ERROR: "err.NETWORK_ERROR.hint",
  SERVER_ERROR: "err.SERVER_ERROR.hint",
  AUTHENTICATION_FAILED: "err.AUTHENTICATION_FAILED.hint",
  AUTHORIZATION_ERROR: "err.AUTHORIZATION_ERROR.hint",
  WEEKLY_CAP_EXCEEDED: "err.WEEKLY_CAP_EXCEEDED.hint",
  AVAILABILITY_REJECTED: "err.AVAILABILITY_REJECTED.hint",
  INACTIVE_ASSISTANT: "err.INACTIVE_ASSISTANT.hint",
  LAB_CLOSED: "err.LAB_CLOSED.hint",
  MACHINE_UNAVAILABLE: "err.MACHINE_UNAVAILABLE.hint",
  RESERVATION_LIMIT: "err.RESERVATION_LIMIT.hint",
  MONTH_CLOSURE_ERROR: "err.MONTH_CLOSURE_ERROR.hint",
  ATTENDANCE_ALREADY_OPEN: "err.ATTENDANCE_ALREADY_OPEN.hint",
  ATTENDANCE_TOO_SHORT: "err.ATTENDANCE_TOO_SHORT.hint",
  CLOCK_NOT_SIMULATED: "err.CLOCK_NOT_SIMULATED.hint",
  NOT_FOUND: "err.NOT_FOUND.hint",
};

/** Codes whose localized text already explains everything (no raw detail needed). */
const SELF_EXPLANATORY = new Set([
  "NETWORK_ERROR",
  "AUTHENTICATION_FAILED",
  "WEEKLY_CAP_EXCEEDED",
  "AVAILABILITY_REJECTED",
  "INACTIVE_ASSISTANT",
  "LAB_CLOSED",
  "MACHINE_UNAVAILABLE",
  "ATTENDANCE_TOO_SHORT",
  "CLOCK_NOT_SIMULATED",
]);

export function describeError(err: unknown, t: TranslateFn, context: ErrorContext = "generic"): FriendlyError {
  const code = err instanceof ApiError ? err.code : "UNKNOWN";
  const raw = err instanceof Error ? err.message : String(err ?? "");

  if (code === "OVERLAP_ERROR") {
    const reservation = context === "reservation";
    return {
      code,
      title: t(reservation ? "err.OVERLAP_ERROR.reservation.title" : "err.OVERLAP_ERROR.shift.title"),
      hint: t(reservation ? "err.OVERLAP_ERROR.reservation.hint" : "err.OVERLAP_ERROR.shift.hint"),
      detail: raw,
    };
  }
  if (code === "RESERVATION_LIMIT") {
    const weekly = /weekly/i.test(raw);
    return {
      code,
      title: t(weekly ? "err.RESERVATION_LIMIT.weekly.title" : "err.RESERVATION_LIMIT.title"),
      hint: t(weekly ? "err.RESERVATION_LIMIT.weekly.hint" : "err.RESERVATION_LIMIT.hint"),
    };
  }
  if (code === "MONTH_CLOSURE_ERROR") {
    let hintKey: TranslationKey = "err.MONTH_CLOSURE_ERROR.hint";
    if (/already/i.test(raw)) hintKey = "err.MONTH_CLOSURE_ERROR.closed";
    else if (/open attendance|still open/i.test(raw)) hintKey = "err.MONTH_CLOSURE_ERROR.open";
    else if (/tariff/i.test(raw)) hintKey = "err.MONTH_CLOSURE_ERROR.tariff";
    else if (/not.*(ended|finished|over)|before/i.test(raw)) hintKey = "err.MONTH_CLOSURE_ERROR.notEnded";
    return { code, title: t("err.MONTH_CLOSURE_ERROR.title"), hint: t(hintKey), detail: raw };
  }
  if (code === "INVARIANT_VIOLATION" && /past/i.test(raw)) {
    return { code, title: t("err.past.title"), hint: t("err.past.hint") };
  }
  if (code === "INVARIANT_VIOLATION" && /check_out must be/i.test(raw)) {
    return { code, title: t("err.checkout.title"), hint: t("err.checkout.hint") };
  }
  if (code === "INVARIANT_VIOLATION" && /grace/i.test(raw)) {
    return { code, title: t("err.grace.title"), hint: t("err.grace.hint") };
  }
  if (code === "AUTHORIZATION_ERROR" && context === "closure") {
    return { code, title: t("err.AUTHORIZATION_ERROR.title"), hint: t("err.AUTHORIZATION_ERROR.closure") };
  }
  const titleKey = TITLE_BY_CODE[code];
  const hintKey = HINT_BY_CODE[code];
  if (titleKey && hintKey) {
    return {
      code,
      title: t(titleKey),
      hint: t(hintKey),
      detail: SELF_EXPLANATORY.has(code) ? undefined : raw,
    };
  }
  return { code, title: t("err.generic.title"), hint: t("err.generic.hint"), detail: raw || undefined };
}

/** One-line version for toasts. */
export function errorLine(err: unknown, t: TranslateFn, context: ErrorContext = "generic"): string {
  const e = describeError(err, t, context);
  return `${e.title}. ${e.hint}`;
}
