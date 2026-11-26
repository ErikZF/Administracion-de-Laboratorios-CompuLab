/**
 * Client-side mirror of the business rules, used ONLY to inform the user
 * up-front (error prevention). The backend stays the authority: every action
 * is validated again by the domain and its errors are mapped in errors.ts.
 */
import type {
  AssistantDTO,
  AttendanceRecordDTO,
  ReservationDTO,
  ShiftDTO,
  StateSnapshotResponse,
  TariffPolicyDTO,
} from "../types/api";
import {
  compareDateTime,
  firstDayAfterMonth,
  isoWeekOf,
  overlaps,
  sameWeek,
  splitDateTime,
  toMinutes,
  type IsoWeek,
} from "./time";

export const RESERVATION_MAX_MINUTES = 120;
export const RESERVATION_WEEKLY_HOURS = 6;
export const RESERVATION_MAX_ACTIVE = 1;
export const NO_SHOW_GRACE_MINUTES = 15;
export const SURCHARGE_FROM_MINUTES = 18 * 60;
export const DAY_START_MINUTES = 7 * 60;
export const DAY_END_MINUTES = 22 * 60;

export interface Now {
  date: string;
  minutes: number;
  week: IsoWeek;
}

export function getNow(data: StateSnapshotResponse): Now {
  const { date, minutes } = splitDateTime(data.clock);
  return { date, minutes, week: data.clock_iso_week as IsoWeek };
}

/* ----------------------------------------------------------------- Labs -- */

export function labName(data: StateSnapshotResponse, labId: string): string {
  return data.labs.find((l) => l.lab_id === labId)?.name ?? labId;
}

export function scheduledShiftsFor(data: StateSnapshotResponse, labId: string, date: string): ShiftDTO[] {
  return data.shifts
    .filter((s) => s.lab_id === labId && s.day_date === date && s.status === "SCHEDULED")
    .sort((a, b) => toMinutes(a.start_time) - toMinutes(b.start_time));
}

/** The shift that keeps the lab open at the given moment, if any. */
export function shiftCovering(
  data: StateSnapshotResponse,
  labId: string,
  date: string,
  start: number,
  end: number
): ShiftDTO | undefined {
  return scheduledShiftsFor(data, labId, date).find(
    (s) => toMinutes(s.start_time) <= start && toMinutes(s.end_time) >= end
  );
}

export function nextOpening(data: StateSnapshotResponse, labId: string): ShiftDTO | undefined {
  const now = getNow(data);
  return data.shifts
    .filter((s) => s.lab_id === labId && s.status === "SCHEDULED")
    .filter((s) => compareDateTime(s.day_date, toMinutes(s.start_time), now.date, now.minutes) > 0)
    .sort((a, b) =>
      compareDateTime(a.day_date, toMinutes(a.start_time), b.day_date, toMinutes(b.start_time))
    )[0];
}

/* --------------------------------------------------------- Reservations -- */

export function countsTowardWeeklyLimit(r: ReservationDTO): boolean {
  return r.status === "ACTIVE" || r.status === "CHECKED_IN" || r.status === "COMPLETED";
}

export function studentReservations(data: StateSnapshotResponse, studentId: string): ReservationDTO[] {
  return data.reservations.filter((r) => r.student_id === studentId);
}

export function studentHoursInWeek(
  data: StateSnapshotResponse,
  studentId: string,
  week: IsoWeek
): number {
  return studentReservations(data, studentId)
    .filter((r) => countsTowardWeeklyLimit(r) && sameWeek(isoWeekOf(r.day_date), week))
    .reduce((sum, r) => sum + r.duration_hours, 0);
}

export function occupyingReservation(data: StateSnapshotResponse, studentId: string): ReservationDTO | undefined {
  return studentReservations(data, studentId).find((r) => r.is_occupying);
}

export function machineBusy(
  data: StateSnapshotResponse,
  machineId: string,
  date: string,
  start: number,
  end: number
): ReservationDTO | undefined {
  return data.reservations.find(
    (r) =>
      r.machine_id === machineId &&
      r.is_occupying &&
      r.day_date === date &&
      overlaps(toMinutes(r.start_time), toMinutes(r.end_time), start, end)
  );
}

/** Minutes left before an ACTIVE reservation is released as a no-show. */
export function minutesUntilRelease(r: ReservationDTO, now: Now): number | null {
  if (r.status !== "ACTIVE") return null;
  const deadline = toMinutes(r.start_time) + NO_SHOW_GRACE_MINUTES;
  if (r.day_date !== now.date) return r.day_date > now.date ? Infinity : -Infinity;
  return deadline - now.minutes;
}

/* -------------------------------------------------------------- Shifts -- */

export function qualifiesForSurcharge(date: string, start: number): { night: boolean; weekend: boolean } {
  const [y, m, d] = date.split("-").map(Number);
  const dow = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return { night: start >= SURCHARGE_FROM_MINUTES, weekend: dow === 0 || dow === 6 };
}

export function assistantWeekHours(data: StateSnapshotResponse, assistantId: string, week: IsoWeek): number {
  return data.shifts
    .filter(
      (s) =>
        s.assistant_id === assistantId &&
        (s.status === "SCHEDULED" || s.status === "COMPLETED") &&
        sameWeek(s.iso_week, week)
    )
    .reduce((sum, s) => sum + s.duration_hours, 0);
}

export function isWithinAvailability(
  assistant: AssistantDTO,
  labId: string,
  date: string,
  start: number,
  end: number
): boolean {
  const [y, m, d] = date.split("-").map(Number);
  const weekday = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return assistant.availability.some(
    (b) =>
      b.lab_id === labId &&
      b.weekday === weekday &&
      toMinutes(b.start_time) <= start &&
      toMinutes(b.end_time) >= end
  );
}

export type CheckState = "ok" | "fail" | "warn" | "info";

export interface ShiftDraft {
  labId: string;
  assistantId: string;
  date: string;
  start: string;
  end: string;
  accepted: boolean;
}

export interface ShiftEvaluation {
  valid: boolean;
  durationHours: number;
  weekAssigned: number;
  cap: number;
  projected: number;
  assistantConflict?: ShiftDTO;
  labConflict?: ShiftDTO;
  outsideAvailability: boolean;
  inactive: boolean;
  surcharge: { night: boolean; weekend: boolean };
  inPast: boolean;
  timeError: boolean;
}

export function evaluateShift(data: StateSnapshotResponse, draft: ShiftDraft): ShiftEvaluation | null {
  const assistant = data.assistants.find((a) => a.assistant_id === draft.assistantId);
  if (!assistant || !draft.date || !draft.start || !draft.end) return null;
  const start = toMinutes(draft.start);
  const end = toMinutes(draft.end);
  const timeError = !(end > start);
  const durationHours = timeError ? 0 : (end - start) / 60;
  const week = isoWeekOf(draft.date);
  const weekAssigned = assistantWeekHours(data, assistant.assistant_id, week);
  const projected = weekAssigned + durationHours;
  const assistantConflict = timeError
    ? undefined
    : data.shifts.find(
        (s) =>
          s.assistant_id === assistant.assistant_id &&
          s.status === "SCHEDULED" &&
          s.day_date === draft.date &&
          overlaps(toMinutes(s.start_time), toMinutes(s.end_time), start, end)
      );
  const labConflict = timeError
    ? undefined
    : data.shifts.find(
        (s) =>
          s.lab_id === draft.labId &&
          s.status === "SCHEDULED" &&
          s.day_date === draft.date &&
          s.assistant_id !== assistant.assistant_id &&
          overlaps(toMinutes(s.start_time), toMinutes(s.end_time), start, end)
      );
  const outsideAvailability = !timeError && !isWithinAvailability(assistant, draft.labId, draft.date, start, end);
  const inactive = assistant.status !== "ACTIVE";
  const now = getNow(data);
  const inPast = compareDateTime(draft.date, start, now.date, now.minutes) < 0;
  const valid =
    !timeError &&
    !inactive &&
    !assistantConflict &&
    !labConflict &&
    projected <= assistant.weekly_hours_cap &&
    (!outsideAvailability || draft.accepted);
  return {
    valid,
    durationHours,
    weekAssigned,
    cap: assistant.weekly_hours_cap,
    projected,
    assistantConflict,
    labConflict,
    outsideAvailability,
    inactive,
    surcharge: qualifiesForSurcharge(draft.date, start),
    inPast,
    timeError,
  };
}

/* ------------------------------------------------------------- Payroll -- */

export interface PayrollPreviewLine {
  assistant: AssistantDTO | undefined;
  assistantId: string;
  workedHours: number;
  regularHours: number;
  surchargeHours: number;
  excessHours: number;
  estimatedPay: number;
  records: number;
}

export interface MonthStatus {
  year: number;
  month: number;
  key: string;
  closed: boolean;
  ended: boolean;
  availableFrom: string;
  openRecords: AttendanceRecordDTO[];
  recordCount: number;
}

function recordMonth(r: AttendanceRecordDTO): [number, number] {
  const [y, m] = r.check_in.slice(0, 7).split("-").map(Number);
  return [y, m];
}

/** Months that have attendance (plus the previous month), newest first. */
export function listMonths(data: StateSnapshotResponse): MonthStatus[] {
  const keys = new Map<string, [number, number]>();
  for (const r of data.attendance_records) {
    const [y, m] = recordMonth(r);
    keys.set(`${y}-${m}`, [y, m]);
  }
  for (const c of data.closures) keys.set(`${c.year}-${c.month}`, [c.year, c.month]);
  const [cy, cm] = data.clock_date.split("-").map(Number);
  const prev: [number, number] = cm === 1 ? [cy - 1, 12] : [cy, cm - 1];
  keys.set(`${prev[0]}-${prev[1]}`, prev);
  return [...keys.values()]
    .sort((a, b) => (b[0] - a[0]) * 12 + (b[1] - a[1]))
    .map(([year, month]) => {
      const records = data.attendance_records.filter((r) => {
        const [y, m] = recordMonth(r);
        return y === year && m === month;
      });
      const availableFrom = firstDayAfterMonth(year, month);
      return {
        year,
        month,
        key: `${year}-${String(month).padStart(2, "0")}`,
        closed: data.closures.some((c) => c.year === year && c.month === month),
        ended: data.clock_date >= availableFrom,
        availableFrom,
        openRecords: records.filter((r) => !r.is_closed),
        recordCount: records.length,
      };
    });
}

/**
 * Estimated payroll for a month, following the same rules as the domain
 * (weekly cap consumed in chronological order, previous-month days of a
 * shared ISO week count toward the cap but are not paid). Shown as an
 * estimate; the official figures come from the closure itself.
 */
export function previewPayroll(
  data: StateSnapshotResponse,
  year: number,
  month: number,
  tariff: TariffPolicyDTO | null
): PayrollPreviewLine[] {
  const inMonth = (r: AttendanceRecordDTO) => {
    const [y, m] = recordMonth(r);
    return y === year && m === month;
  };
  const monthStart = `${year}-${String(month).padStart(2, "0")}-01`;
  const closed = data.attendance_records.filter((r) => r.is_closed);
  const byAssistant = new Map<string, AttendanceRecordDTO[]>();
  for (const r of closed.filter(inMonth)) {
    const list = byAssistant.get(r.assistant_id) ?? [];
    list.push(r);
    byAssistant.set(r.assistant_id, list);
  }
  const lines: PayrollPreviewLine[] = [];
  for (const [assistantId, records] of [...byAssistant.entries()].sort()) {
    const assistant = data.assistants.find((a) => a.assistant_id === assistantId);
    const cap = assistant?.weekly_hours_cap ?? Infinity;
    const weeks = new Map<string, AttendanceRecordDTO[]>();
    for (const r of records) {
      const key = r.iso_week.join("-");
      weeks.set(key, [...(weeks.get(key) ?? []), r]);
    }
    let regular = 0;
    let surcharge = 0;
    let excess = 0;
    for (const [key, weekRecords] of weeks) {
      const prior = closed
        .filter(
          (r) => r.assistant_id === assistantId && r.iso_week.join("-") === key && r.check_in.slice(0, 10) < monthStart
        )
        .reduce((s, r) => s + r.worked_hours, 0);
      let remaining = Math.max(cap - prior, 0);
      for (const r of [...weekRecords].sort((a, b) => a.check_in.localeCompare(b.check_in))) {
        const paid = Math.min(r.worked_hours, remaining);
        remaining -= paid;
        excess += r.worked_hours - paid;
        if (r.qualifies_for_surcharge) surcharge += paid;
        else regular += paid;
      }
    }
    const rate = tariff ? (assistant?.category === "B" ? tariff.rate_cat_b : tariff.rate_cat_a) : 0;
    const surchargeRate = rate * (1 + (tariff?.surcharge_percent ?? 0) / 100);
    lines.push({
      assistant,
      assistantId,
      workedHours: regular + surcharge + excess,
      regularHours: regular,
      surchargeHours: surcharge,
      excessHours: excess,
      estimatedPay: regular * rate + surcharge * surchargeRate,
      records: records.length,
    });
  }
  return lines;
}
