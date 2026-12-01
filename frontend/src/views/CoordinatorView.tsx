import { useEffect, useMemo, useRef, useState } from "react";
import { apiClient } from "../api/client";
import type { ToastOptions } from "../components/ToastRegion";
import { useLanguage } from "../i18n/LanguageContext";
import {
  FULL_WEEKDAYS_MON_FIRST,
  MONTHS_SHORT,
  SHORT_WEEKDAYS_MON_FIRST,
  type Language,
  type TranslateFn,
  type TranslationKey,
} from "../i18n/translations";
import type {
  AssistantDTO,
  IsoWeekTuple,
  StateSnapshotResponse,
} from "../types/api";
import {
  formatHours,
  getLabCampusLabel,
  getLabDisplayName,
  isWeekendIso,
} from "../utils/format";

const STATUS_LABEL_KEYS: Record<string, TranslationKey> = {
  ACTIVE: "coord.status.ACTIVE",
  RESIGNED: "coord.status.RESIGNED",
  DISMISSED: "coord.status.DISMISSED",
};

const CAL_START_HOUR = 7;
const CAL_END_HOUR = 21;
const CAL_ROW_PX = 36;
const CAL_HOURS = Array.from(
  { length: CAL_END_HOUR - CAL_START_HOUR },
  (_, i) => CAL_START_HOUR + i
);

function buildTimeOptions(startMin: number, endMin: number): string[] {
  const opts: string[] = [];
  for (let m = startMin; m <= endMin; m += 30) {
    const h = String(Math.floor(m / 60)).padStart(2, "0");
    const min = String(m % 60).padStart(2, "0");
    opts.push(`${h}:${min}`);
  }
  return opts;
}

const START_TIME_OPTIONS = buildTimeOptions(CAL_START_HOUR * 60, (CAL_END_HOUR - 1) * 60 + 30);
const END_TIME_OPTIONS = buildTimeOptions(CAL_START_HOUR * 60 + 30, CAL_END_HOUR * 60);

function shortAssistantName(fullName: string): string {
  const parts = fullName.trim().split(/\s+/);
  if (parts.length <= 1) return fullName;
  return `${parts[0]} ${parts[1][0]}.`;
}

function getMondayOfWeek(isoDate: string): string {
  const dt = parseUtcDate(isoDate);
  if (!dt) return isoDate;
  const monBased = (dt.getUTCDay() + 6) % 7;
  dt.setUTCDate(dt.getUTCDate() - monBased);
  return dt.toISOString().slice(0, 10);
}

function parseUtcDate(dateStr: string | null | undefined): Date | null {
  if (typeof dateStr !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    return null;
  }
  const [y, m, d] = dateStr.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (
    dt.getUTCFullYear() !== y ||
    dt.getUTCMonth() !== m - 1 ||
    dt.getUTCDate() !== d
  ) {
    return null;
  }
  return dt;
}

function formatUtcDate(dt: Date): string {
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function pythonWeekday(dt: Date): number {
  return (dt.getUTCDay() + 6) % 7;
}

function getIsoWeek(dateStr: string): IsoWeekTuple | null {
  const dt = parseUtcDate(dateStr);
  if (!dt) return null;
  const tmp = new Date(dt.getTime());
  const dayNum = tmp.getUTCDay() || 7;
  tmp.setUTCDate(tmp.getUTCDate() + 4 - dayNum);
  const isoYear = tmp.getUTCFullYear();
  const yearStart = new Date(Date.UTC(isoYear, 0, 1));
  const isoWeek = Math.ceil(
    ((tmp.getTime() - yearStart.getTime()) / 86400000 + 1) / 7
  );
  return [isoYear, isoWeek];
}

function nextDateForWeekday(targetWeekday: number, baseDateStr: string): string {
  const base = parseUtcDate(baseDateStr);
  if (!base) return baseDateStr || "";
  const currentWeekday = pythonWeekday(base);
  const delta = (targetWeekday - currentWeekday + 7) % 7;
  const target = new Date(base.getTime());
  target.setUTCDate(target.getUTCDate() + delta);
  return formatUtcDate(target);
}

function parseTimeMinutes(timeStr: string | null | undefined): number | null {
  if (typeof timeStr !== "string" || !/^\d{2}:\d{2}$/.test(timeStr)) {
    return null;
  }
  const [hh, mm] = timeStr.split(":").map(Number);
  if (hh < 0 || hh > 23 || mm < 0 || mm > 59) return null;
  return hh * 60 + mm;
}

function minutesToTimeStr(totalMinutes: number): string {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, totalMinutes));
  const hh = String(Math.floor(clamped / 60)).padStart(2, "0");
  const mm = String(clamped % 60).padStart(2, "0");
  return `${hh}:${mm}`;
}

function addDaysUtc(dateStr: string, offsetDays: number): string {
  const dt = parseUtcDate(dateStr);
  if (!dt) return dateStr || "";
  dt.setUTCDate(dt.getUTCDate() + offsetDays);
  return formatUtcDate(dt);
}

function formatWeekTag(isoWeek: IsoWeekTuple | null | undefined): string {
  if (!isoWeek || isoWeek.length < 2) return "--";
  return `W${String(isoWeek[1]).padStart(2, "0")}`;
}

function pickPreferredAssistantForLab(
  assistants: AssistantDTO[],
  labId: string
): string {
  const active = assistants.filter((a) => a.status === "ACTIVE");
  const withAvail = active.find((a) =>
    (a.availability || []).some((b) => b.lab_id === labId)
  );
  return (withAvail || active[0] || assistants[0])?.assistant_id || "";
}

function getAssistantHoursForWeek(
  data: StateSnapshotResponse,
  assistantId: string,
  isoWeek: IsoWeekTuple | null
): number {
  if (!isoWeek) return 0;
  const [targetYear, targetWeek] = isoWeek;
  return (data.shifts || []).reduce((acc, shift) => {
    if (
      shift.assistant_id === assistantId &&
      (shift.status === "SCHEDULED" || shift.status === "COMPLETED") &&
      Array.isArray(shift.iso_week) &&
      shift.iso_week[0] === targetYear &&
      shift.iso_week[1] === targetWeek
    ) {
      return acc + Number(shift.duration_hours || 0);
    }
    return acc;
  }, 0);
}

interface ShiftCandidate {
  coordinatorId: string;
  labId: string;
  assistantId: string;
  dayDate: string;
  startTime: string;
  endTime: string;
  override: boolean;
}

interface ValidationHint {
  text: string;
  kind: "warn" | "ok";
}

interface ShiftValidationResult {
  errors: string[];
  hints: ValidationHint[];
  targetWeek: IsoWeekTuple;
  assignedHours: number;
  slotHours: number;
}

function evaluateShiftPreValidation(
  data: StateSnapshotResponse,
  candidate: ShiftCandidate,
  lang: Language,
  t: TranslateFn
): ShiftValidationResult {
  const coordinators = data.coordinators || [];
  const assistants = data.assistants || [];
  const shifts = data.shifts || [];

  const coord = coordinators.find(
    (c) => c.coordinator_id === candidate.coordinatorId
  );
  const assistant = assistants.find(
    (a) => a.assistant_id === candidate.assistantId
  );
  const labId = candidate.labId;

  const errors: string[] = [];
  const hints: ValidationHint[] = [];

  if (!coord) {
    errors.push(t("coord.val.selectCoord"));
    return {
      errors,
      hints,
      targetWeek: data.clock_iso_week,
      assignedHours: 0,
      slotHours: 0,
    };
  }

  if (!labId) {
    errors.push(t("coord.val.selectLab"));
  } else if (
    coord.role !== "SUPPORT_COORDINATOR" &&
    coord.assigned_lab_id !== labId
  ) {
    errors.push(
      t("coord.val.unauthorized", {
        name: coord.full_name,
        assigned: coord.assigned_lab_id || "",
        lab: labId,
      })
    );
  }

  if (!assistant) {
    errors.push(t("coord.val.selectAsst"));
    return {
      errors,
      hints,
      targetWeek: data.clock_iso_week,
      assignedHours: 0,
      slotHours: 0,
    };
  }

  if (assistant.status !== "ACTIVE") {
    const statusKey = STATUS_LABEL_KEYS[assistant.status];
    const label = statusKey ? t(statusKey) : assistant.status;
    errors.push(
      t("coord.val.inactiveAsst", {
        name: assistant.full_name,
        status: label,
      })
    );
  }

  const parsedDate = parseUtcDate(candidate.dayDate);
  const startMin = parseTimeMinutes(candidate.startTime);
  const endMin = parseTimeMinutes(candidate.endTime);

  if (!parsedDate) {
    errors.push(t("coord.val.invalidDate"));
  }
  if (startMin === null || endMin === null) {
    errors.push(t("coord.val.invalidTimes"));
  } else if (endMin <= startMin) {
    errors.push(t("coord.val.endBeforeStart"));
  }

  const targetWeek =
    (parsedDate ? getIsoWeek(candidate.dayDate) : null) || data.clock_iso_week;
  const assignedHours = getAssistantHoursForWeek(
    data,
    assistant.assistant_id,
    targetWeek
  );
  const slotHours =
    startMin !== null && endMin !== null && endMin > startMin
      ? (endMin - startMin) / 60
      : 0;

  if (parsedDate && startMin !== null && endMin !== null && endMin > startMin) {
    const labOverlap = shifts.find((s) => {
      if (
        s.status !== "SCHEDULED" ||
        s.lab_id !== labId ||
        s.day_date !== candidate.dayDate
      ) {
        return false;
      }
      const sStart = parseTimeMinutes(s.start_time);
      const sEnd = parseTimeMinutes(s.end_time);
      return sStart !== null && sEnd !== null && startMin < sEnd && sStart < endMin;
    });
    if (labOverlap) {
      errors.push(
        t("coord.val.labOverlap", {
          lab: labId,
          id: labOverlap.shift_id,
          start: labOverlap.start_time,
          end: labOverlap.end_time,
        })
      );
    }

    const assistantOverlap = shifts.find((s) => {
      if (
        s.status !== "SCHEDULED" ||
        s.assistant_id !== assistant.assistant_id ||
        s.day_date !== candidate.dayDate
      ) {
        return false;
      }
      const sStart = parseTimeMinutes(s.start_time);
      const sEnd = parseTimeMinutes(s.end_time);
      return sStart !== null && sEnd !== null && startMin < sEnd && sStart < endMin;
    });
    if (assistantOverlap) {
      errors.push(
        t("coord.val.asstOverlap", {
          name: assistant.full_name,
          lab: assistantOverlap.lab_id,
          start: assistantOverlap.start_time,
          end: assistantOverlap.end_time,
        })
      );
    }

    const projected = assignedHours + slotHours;
    if (projected > assistant.weekly_hours_cap) {
      errors.push(
        t("coord.val.weeklyCap", {
          tag: formatWeekTag(targetWeek),
          assigned: formatHours(assignedHours),
          slot: formatHours(slotHours),
          proj: formatHours(projected),
          cap: formatHours(assistant.weekly_hours_cap),
        })
      );
    }

    const weekday = pythonWeekday(parsedDate);
    const coveredByAvailability = (assistant.availability || []).some((block) => {
      if (block.lab_id !== labId || block.weekday !== weekday) return false;
      const bStart = parseTimeMinutes(block.start_time);
      const bEnd = parseTimeMinutes(block.end_time);
      return (
        bStart !== null && bEnd !== null && bStart <= startMin && endMin <= bEnd
      );
    });

    if (!coveredByAvailability) {
      if (!candidate.override) {
        errors.push(
          t("coord.val.outsideAvail", {
            name: assistant.full_name,
            lab: labId,
            day: FULL_WEEKDAYS_MON_FIRST[lang][weekday] || "",
          })
        );
      } else {
        hints.push({ text: t("coord.hint.overrideAccepted"), kind: "warn" });
      }
    }

    const surchargePct = Number(data.tariff_policy?.surcharge_percent ?? 25);
    const isSurcharge = startMin >= 18 * 60 || weekday >= 5;
    if (errors.length === 0) {
      if (isSurcharge) {
        const reason =
          weekday >= 5 ? t("coord.hint.weekend") : t("coord.hint.night");
        hints.push({
          text: t("coord.hint.surcharge", {
            pct: formatHours(surchargePct),
            reason,
          }),
          kind: "warn",
        });
      } else if (hints.length === 0) {
        hints.push({
          text: t("coord.hint.validShift", {
            slot: formatHours(slotHours),
            lab: labId,
            proj: formatHours(projected),
            cap: formatHours(assistant.weekly_hours_cap),
          }),
          kind: "ok",
        });
      }
    }
  }

  return { errors, hints, targetWeek, assignedHours, slotHours };
}

function findSmartInitialSlot(
  data: StateSnapshotResponse,
  coordinatorId: string,
  labId: string,
  assistantId: string,
  lang: Language,
  t: TranslateFn
): { dayDate: string; startTime: string; endTime: string } {
  const assistant = (data.assistants || []).find(
    (a) => a.assistant_id === assistantId
  );
  const fallback = {
    dayDate: data.clock_date,
    startTime: "08:00",
    endTime: "12:00",
  };
  if (!assistant || !data.clock_date) return fallback;

  const durations = [240, 180, 120, 60];
  for (const dur of durations) {
    for (let offset = 0; offset < 14; offset += 1) {
      const dayDate = addDaysUtc(data.clock_date, offset);
      const parsed = parseUtcDate(dayDate);
      if (!parsed) continue;
      const weekday = pythonWeekday(parsed);

      const blocks = (assistant.availability || []).filter(
        (b) => b.lab_id === labId && b.weekday === weekday
      );

      for (const block of blocks) {
        const bStart = parseTimeMinutes(block.start_time);
        const bEnd = parseTimeMinutes(block.end_time);
        if (bStart === null || bEnd === null || bEnd - bStart < dur) continue;

        const candidates: number[] = [];
        for (const anchor of [bStart, 13 * 60, 8 * 60, 14 * 60, 17 * 60]) {
          if (
            anchor >= bStart &&
            anchor + dur <= bEnd &&
            !candidates.includes(anchor)
          ) {
            candidates.push(anchor);
          }
        }
        for (let t = bStart; t + dur <= bEnd; t += 60) {
          if (!candidates.includes(t)) candidates.push(t);
        }

        for (const sMin of candidates) {
          const startTime = minutesToTimeStr(sMin);
          const endTime = minutesToTimeStr(sMin + dur);
          const check = evaluateShiftPreValidation(
            data,
            {
              coordinatorId,
              labId,
              assistantId,
              dayDate,
              startTime,
              endTime,
              override: false,
            },
            lang,
            t
          );
          if (check.errors.length === 0) {
            return { dayDate, startTime, endTime };
          }
        }
      }
    }
  }

  return fallback;
}

interface CoordinatorViewProps {
  data: StateSnapshotResponse;
  selectedPersonaId: string;
  onRefresh: () => Promise<void>;
  onToast: (message: string, options?: ToastOptions) => void;
}

export function CoordinatorView({
  data,
  selectedPersonaId,
  onRefresh,
  onToast,
}: CoordinatorViewProps) {
  const { lang, t } = useLanguage();
  const coordinators = data.coordinators || [];
  const labs = data.labs || [];
  const assistants = data.assistants || [];
  const shifts = data.shifts || [];

  const coordinatorId = useMemo(() => {
    if (coordinators.some((c) => c.coordinator_id === selectedPersonaId)) {
      return selectedPersonaId;
    }
    const pref =
      coordinators.find((c) => c.coordinator_id === "C-C1") ||
      coordinators.find((c) => c.assigned_lab_id) ||
      coordinators[0];
    return pref?.coordinator_id || "";
  }, [coordinators, selectedPersonaId]);

  const activeCoord = coordinators.find(
    (c) => c.coordinator_id === coordinatorId
  );

  const [labId, setLabId] = useState<string>(
    activeCoord?.assigned_lab_id || labs[0]?.lab_id || ""
  );
  const [assistantId, setAssistantId] = useState<string>(() =>
    pickPreferredAssistantForLab(
      assistants,
      activeCoord?.assigned_lab_id || labs[0]?.lab_id || ""
    )
  );
  const [dayDate, setDayDate] = useState<string>(data.clock_date);
  const [startTime, setStartTime] = useState<string>("08:00");
  const [endTime, setEndTime] = useState<string>("12:00");
  const [override, setOverride] = useState<boolean>(false);
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [interacted, setInteracted] = useState<boolean>(false);
  const [serverError, setServerError] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [weekOffset, setWeekOffset] = useState<number>(0);
  const labTabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // When coordinator persona changes, reset slot & default lab
  useEffect(() => {
    const nextLab =
      activeCoord?.assigned_lab_id &&
      labs.some((l) => l.lab_id === activeCoord.assigned_lab_id)
        ? activeCoord.assigned_lab_id
        : labs[0]?.lab_id || "";
    const nextAsst = pickPreferredAssistantForLab(assistants, nextLab);
    const smart = findSmartInitialSlot(
      data,
      coordinatorId,
      nextLab,
      nextAsst,
      lang,
      t
    );
    setLabId(nextLab);
    setAssistantId(nextAsst);
    setDayDate(smart.dayDate);
    setStartTime(smart.startTime);
    setEndTime(smart.endTime);
    setOverride(false);
    setShowAdvanced(false);
    setInteracted(false);
    setServerError("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coordinatorId]);

  const validation = useMemo(
    () =>
      evaluateShiftPreValidation(
        data,
        {
          coordinatorId,
          labId,
          assistantId,
          dayDate,
          startTime,
          endTime,
          override,
        },
        lang,
        t
      ),
    [
      data,
      coordinatorId,
      labId,
      assistantId,
      dayDate,
      startTime,
      endTime,
      override,
      lang,
      t,
    ]
  );

  const assistantById = useMemo(
    () => new Map(assistants.map((a) => [a.assistant_id, a])),
    [assistants]
  );

  const displayedMonday = useMemo(() => {
    const baseMonday = getMondayOfWeek(data.clock_date);
    return addDaysUtc(baseMonday, weekOffset * 7);
  }, [data.clock_date, weekOffset]);

  const weekDays = useMemo(
    () => Array.from({ length: 7 }, (_, i) => addDaysUtc(displayedMonday, i)),
    [displayedMonday]
  );

  const weekDaySet = useMemo(() => new Set(weekDays), [weekDays]);

  const displayedIsoWeek = useMemo(
    () => getIsoWeek(displayedMonday) || data.clock_iso_week,
    [displayedMonday, data.clock_iso_week]
  );

  const calendarLabShifts = useMemo(
    () =>
      shifts.filter((s) => s.lab_id === labId && weekDaySet.has(s.day_date)),
    [shifts, labId, weekDaySet]
  );

  const otherLabAssistantShifts = useMemo(
    () =>
      assistantId
        ? shifts.filter(
            (s) =>
              s.assistant_id === assistantId &&
              s.lab_id !== labId &&
              weekDaySet.has(s.day_date)
          )
        : [],
    [shifts, assistantId, labId, weekDaySet]
  );

  const calendarStats = useMemo(() => {
    let totalHours = 0;
    let uncovered = 0;
    for (const s of calendarLabShifts) {
      totalHours += Number(s.duration_hours || 0);
      if (s.status === "UNCOVERED") uncovered += 1;
    }
    return {
      count: calendarLabShifts.length,
      hours: formatHours(totalHours),
      uncovered,
    };
  }, [calendarLabShifts]);

  const ghostBlock = useMemo(() => {
    if (!weekDaySet.has(dayDate)) return null;
    const sMin = parseTimeMinutes(startTime);
    const eMin = parseTimeMinutes(endTime);
    if (sMin === null || eMin === null || eMin <= sMin) return null;
    const minBound = CAL_START_HOUR * 60;
    const maxBound = CAL_END_HOUR * 60;
    const clampedStart = Math.max(minBound, Math.min(maxBound, sMin));
    const clampedEnd = Math.max(clampedStart, Math.min(maxBound, eMin));
    if (clampedEnd <= clampedStart) return null;
    return {
      dayDate,
      startTime,
      endTime,
      topPx: ((clampedStart - minBound) / 60) * CAL_ROW_PX,
      heightPx: Math.max(22, ((clampedEnd - clampedStart) / 60) * CAL_ROW_PX),
    };
  }, [weekDaySet, dayDate, startTime, endTime]);

  const selectedAssistant = assistants.find(
    (a) => a.assistant_id === assistantId
  );

  const isLabCoord =
    activeCoord?.role === "LAB_COORDINATOR" &&
    Boolean(activeCoord.assigned_lab_id);
  const selectableLabs = isLabCoord
    ? labs.filter((l) => l.lab_id === activeCoord?.assigned_lab_id)
    : labs;

  const activeCoordLab = activeCoord?.assigned_lab_id
    ? labs.find((l) => l.lab_id === activeCoord.assigned_lab_id)
    : null;
  const subtitleText = activeCoord
    ? `${activeCoord.full_name} · ${
        activeCoordLab
          ? getLabDisplayName(activeCoordLab.lab_id, lang, activeCoordLab.name)
          : t("persona.coordination")
      }`
    : t("coord.subtitleFallback");

  const surchargePct = formatHours(data.tariff_policy?.surcharge_percent ?? 25);
  const shortWeekdays = SHORT_WEEKDAYS_MON_FIRST[lang];
  const fullWeekdays = FULL_WEEKDAYS_MON_FIRST[lang];
  const monthsShort = MONTHS_SHORT[lang];

  const firstDayDate = parseUtcDate(weekDays[0]);
  const lastDayDate = parseUtcDate(weekDays[6]);
  const weekRangeLabel =
    firstDayDate && lastDayDate
      ? `${firstDayDate.getUTCDate()} ${monthsShort[firstDayDate.getUTCMonth()]} – ${lastDayDate.getUTCDate()} ${monthsShort[lastDayDate.getUTCMonth()]}`
      : "";
  const displayedWeekTag = formatWeekTag(displayedIsoWeek);
  const selectedLabObj = labs.find((l) => l.lab_id === labId);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setInteracted(true);
    setServerError("");
    setSubmitting(true);

    try {
      const res = await apiClient.assignShift({
        coordinator_id: coordinatorId,
        lab_id: labId,
        assistant_id: assistantId,
        day_date: dayDate,
        start_time: startTime,
        end_time: endTime,
        assistant_accepted_override: override,
      });
      setSubmitting(false);
      setOverride(false);
      setInteracted(false);
      setServerError("");
      await onRefresh();
      const shift = res.shift;
      onToast(
        t("coord.toast.assigned", {
          id: shift.shift_id,
          lab: shift.lab_id,
          date: shift.day_date,
          start: shift.start_time,
          end: shift.end_time,
        }),
        { kind: "success" }
      );
    } catch (err) {
      setSubmitting(false);
      const msg =
        err instanceof Error ? err.message : t("coord.toast.assignError");
      setServerError(msg);
      onToast(msg, { kind: "error" });
    }
  };

  // Progress bar calculations
  const cap = Number(selectedAssistant?.weekly_hours_cap || 0);
  const assigned = validation.assignedHours;
  const projected = assigned + validation.slotHours;
  const pct = cap > 0 ? Math.min(100, (assigned / cap) * 100) : 0;
  let fillClass = "";
  if (projected > cap || assigned >= cap) {
    fillClass = "is-danger";
  } else if (cap > 0 && projected / cap >= 0.85) {
    fillClass = "is-warn";
  }

  const handleSlotClick = (dayIso: string, hour: number) => {
    const startMin = hour * 60;
    const endMin = Math.min((hour + 4) * 60, CAL_END_HOUR * 60);
    const pad = (m: number) =>
      `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
    setDayDate(dayIso);
    setStartTime(pad(startMin));
    setEndTime(pad(endMin));
    setInteracted(true);
    setServerError("");
  };

  const handleLabTabKeyDown = (
    e: React.KeyboardEvent<HTMLButtonElement>,
    index: number
  ) => {
    if (labs.length === 0) return;
    let nextIndex: number | null = null;
    if (e.key === "ArrowRight") {
      nextIndex = (index + 1) % labs.length;
    } else if (e.key === "ArrowLeft") {
      nextIndex = (index - 1 + labs.length) % labs.length;
    } else if (e.key === "Home") {
      nextIndex = 0;
    } else if (e.key === "End") {
      nextIndex = labs.length - 1;
    }
    if (nextIndex === null) return;
    e.preventDefault();
    const nextLab = labs[nextIndex];
    if (nextLab) {
      setLabId(nextLab.lab_id);
      setInteracted(true);
      setServerError("");
      labTabRefs.current[nextIndex]?.focus();
    }
  };

  return (
    <div className="fluent-shell">
      <div className="ops-workspace coord-workspace">
        <header className="ops-header">
          <h1 className="apple-heading" style={{ margin: 0 }}>
            <span className="apple-heading-strong">{t("coord.title")}</span>
            <span className="apple-heading-muted">{subtitleText}</span>
          </h1>
        </header>

        <div className="coord-planner-layout">
          {/* Left: Weekly Calendar Grid */}
          <section
            className="cal-card"
            aria-label={t("coord.weeklyCoverageAria")}
          >
            <div className="cal-header-row">
              <div className="cal-title-group">
                <span className="ops-cell-primary">
                  {getLabDisplayName(labId, lang, selectedLabObj?.name)}
                </span>
                <div className="cal-kpis" id="coord-shift-count">
                  <span className="cal-kpi-pill">
                    {calendarStats.count}{" "}
                    {calendarStats.count === 1
                      ? t("coord.shiftSingular")
                      : t("coord.shiftPlural")}
                  </span>
                  <span className="cal-kpi-pill">
                    {t("coord.cal.hoursScheduled", {
                      hours: calendarStats.hours,
                    })}
                  </span>
                  <span
                    className={`cal-kpi-pill${
                      calendarStats.uncovered > 0 ? " is-warn" : ""
                    }`}
                  >
                    {t("coord.cal.uncovered", {
                      count: calendarStats.uncovered,
                    })}
                  </span>
                </div>
              </div>

              <div className="cal-week-nav">
                <button
                  type="button"
                  className="cal-week-btn"
                  aria-label={t("coord.cal.prevWeek")}
                  onClick={() => setWeekOffset((w) => w - 1)}
                >
                  ‹
                </button>
                <span className="cal-week-label">
                  {displayedWeekTag} · {weekRangeLabel}
                </span>
                <button
                  type="button"
                  className="cal-week-btn"
                  aria-label={t("coord.cal.nextWeek")}
                  onClick={() => setWeekOffset((w) => w + 1)}
                >
                  ›
                </button>
                {weekOffset !== 0 && (
                  <button
                    type="button"
                    className="cal-week-btn"
                    onClick={() => setWeekOffset(0)}
                  >
                    {t("coord.cal.thisWeek")}
                  </button>
                )}
              </div>
            </div>

            <div className="cal-controls-row">
              <div
                className="ops-filter-bar"
                role="tablist"
                aria-label={t("coord.filterAria")}
              >
                {labs.map((l, idx) => {
                  const active = labId === l.lab_id;
                  return (
                    <button
                      key={l.lab_id}
                      ref={(el) => {
                        labTabRefs.current[idx] = el;
                      }}
                      type="button"
                      className={`ops-filter-tab ${active ? "is-active" : ""}`}
                      role="tab"
                      aria-selected={active}
                      tabIndex={active ? 0 : -1}
                      onKeyDown={(e) => handleLabTabKeyDown(e, idx)}
                      onClick={() => {
                        setLabId(l.lab_id);
                        setInteracted(true);
                        setServerError("");
                      }}
                    >
                      <span>{getLabDisplayName(l.lab_id, lang, l.name)}</span>
                    </button>
                  );
                })}
              </div>
              <span className="ops-hint">{t("coord.cal.clickSlotHint")}</span>
            </div>

            <div className="cal-scroll">
              <div className="cal-grid">
                <div className="cal-corner" />
                {weekDays.map((dayIso, idx) => {
                  const dt = parseUtcDate(dayIso);
                  const isToday = dayIso === data.clock_date;
                  const isWknd = isWeekendIso(dayIso);
                  return (
                    <div
                      key={dayIso}
                      className={`cal-day-head${isToday ? " is-today" : ""}${isWknd ? " is-weekend" : ""}`}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          width: "100%",
                          gap: "0.25rem",
                        }}
                      >
                        <span className="cal-day-num">
                          {dt ? dt.getUTCDate() : dayIso.slice(8)}
                        </span>
                        {isWknd && (
                          <span
                            className="ops-tag is-accent"
                            style={{ fontSize: "10px", padding: "0.08rem 0.35rem" }}
                            title={t("coord.hint.surcharge", {
                              pct: surchargePct,
                              reason: t("coord.hint.weekend"),
                            })}
                          >
                            +{surchargePct}%
                          </span>
                        )}
                      </div>
                      <span className="cal-day-name">
                        {shortWeekdays[idx] || fullWeekdays[idx] || ""}
                      </span>
                    </div>
                  );
                })}

                <div className="cal-hours-col">
                  {CAL_HOURS.map((h) => (
                    <div key={h} className="cal-hour-label">
                      {String(h).padStart(2, "0")}:00
                    </div>
                  ))}
                </div>

                {weekDays.map((dayIso) => {
                  const isToday = dayIso === data.clock_date;
                  const isWeekend = isWeekendIso(dayIso);
                  const dayLabShifts = calendarLabShifts.filter(
                    (s) => s.day_date === dayIso
                  );
                  const dayOtherShifts = otherLabAssistantShifts.filter(
                    (s) => s.day_date === dayIso
                  );
                  const minBound = CAL_START_HOUR * 60;
                  const maxBound = CAL_END_HOUR * 60;

                  return (
                    <div
                      key={dayIso}
                      className={`cal-day-col${isToday ? " is-today" : ""}${isWeekend ? " is-weekend" : ""}`}
                    >
                      {CAL_HOURS.map((h) => (
                        <button
                          key={h}
                          type="button"
                          className="cal-slot-btn"
                          aria-label={`${dayIso} ${String(h).padStart(2, "0")}:00`}
                          onClick={() => handleSlotClick(dayIso, h)}
                        />
                      ))}

                      {dayOtherShifts.map((s) => {
                        const sMin = parseTimeMinutes(s.start_time) ?? minBound;
                        const eMin = parseTimeMinutes(s.end_time) ?? sMin + 60;
                        const topPx =
                          ((Math.max(minBound, sMin) - minBound) / 60) *
                          CAL_ROW_PX;
                        const heightPx = Math.max(
                          22,
                          ((Math.min(maxBound, eMin) -
                            Math.max(minBound, sMin)) /
                            60) *
                            CAL_ROW_PX
                        );
                        const otherLab = labs.find((l) => l.lab_id === s.lab_id);
                        const otherLabName = getLabDisplayName(
                          s.lab_id,
                          lang,
                          otherLab?.name
                        );
                        return (
                          <div
                            key={`other-${s.shift_id}`}
                            className="cal-block is-other-lab"
                            style={{ top: `${topPx}px`, height: `${heightPx}px` }}
                          >
                            <div className="cal-block-head">
                              <span>
                                {s.start_time}–{s.end_time}
                              </span>
                            </div>
                            <span className="cal-block-sub">{otherLabName}</span>
                          </div>
                        );
                      })}

                      {dayLabShifts.map((s) => {
                        const sMin = parseTimeMinutes(s.start_time) ?? minBound;
                        const eMin = parseTimeMinutes(s.end_time) ?? sMin + 60;
                        const topPx =
                          ((Math.max(minBound, sMin) - minBound) / 60) *
                          CAL_ROW_PX;
                        const heightPx = Math.max(
                          22,
                          ((Math.min(maxBound, eMin) -
                            Math.max(minBound, sMin)) /
                            60) *
                            CAL_ROW_PX
                        );
                        const asst = assistantById.get(s.assistant_id);
                        const asstShort = asst
                          ? shortAssistantName(asst.full_name)
                          : s.assistant_id;
                        const blockClass =
                          s.status === "UNCOVERED"
                            ? "is-uncovered"
                            : s.qualifies_for_surcharge
                              ? "is-surcharge"
                              : "is-shift";
                        return (
                          <div
                            key={s.shift_id}
                            className={`cal-block ${blockClass}`}
                            style={{ top: `${topPx}px`, height: `${heightPx}px` }}
                            title={
                              s.qualifies_for_surcharge
                                ? `+${surchargePct}%`
                                : undefined
                            }
                          >
                            <div className="cal-block-head">
                              <span>
                                {s.start_time}–{s.end_time}
                              </span>
                              {s.qualifies_for_surcharge && (
                                <span aria-hidden="true">☾</span>
                              )}
                            </div>
                            <span className="cal-block-sub">{asstShort}</span>
                          </div>
                        );
                      })}

                      {ghostBlock && ghostBlock.dayDate === dayIso && (
                        <div
                          className="cal-block is-ghost"
                          style={{
                            top: `${ghostBlock.topPx}px`,
                            height: `${ghostBlock.heightPx}px`,
                          }}
                        >
                          <div className="cal-block-head">
                            <span>
                              {ghostBlock.startTime}–{ghostBlock.endTime}
                            </span>
                          </div>
                          <span className="cal-block-sub">
                            {selectedAssistant
                              ? shortAssistantName(selectedAssistant.full_name)
                              : ""}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="cal-legend">
              <span className="cal-legend-item">
                <span className="cal-legend-swatch is-shift" />
                <span>{t("coord.cal.legendShift")}</span>
              </span>
              <span className="cal-legend-item">
                <span className="cal-legend-swatch is-surcharge" />
                <span>{t("coord.cal.legendSurcharge")}</span>
              </span>
              <span className="cal-legend-item">
                <span className="cal-legend-swatch is-other-lab" />
                <span>{t("coord.cal.legendOtherLab")}</span>
              </span>
              <span className="cal-legend-item">
                <span className="cal-legend-swatch is-uncovered" />
                <span>{t("coord.cal.legendUncovered")}</span>
              </span>
              <span className="cal-legend-item">
                <span className="cal-legend-swatch is-ghost" />
                <span>{t("coord.cal.legendDraft")}</span>
              </span>
            </div>
          </section>

          {/* Right: Assign Shift Panel */}
          <aside className="coord-assign-card">
            <div className="apple-heading" style={{ margin: 0 }}>
              <span className="apple-heading-strong" style={{ fontSize: "1.08rem" }}>
                {t("coord.assignTitle")}
              </span>
            </div>

            <form
              id="coord-assign-form"
              className="ops-form"
              style={{ gap: "1rem" }}
              noValidate
              onSubmit={(e) => void handleSubmit(e)}
            >
              <div className="ops-field-row">
                <div className="ops-field">
                  <label className="field-label" htmlFor="coord-form-lab">
                    {t("common.laboratory")}
                  </label>
                  <select
                    id="coord-form-lab"
                    className="ops-select"
                    value={labId}
                    disabled={isLabCoord}
                    onChange={(e) => {
                      setLabId(e.target.value);
                      setInteracted(true);
                      setServerError("");
                    }}
                    required
                  >
                    {selectableLabs.map((l) => (
                      <option key={l.lab_id} value={l.lab_id}>
                        {getLabDisplayName(l.lab_id, lang, l.name)} ·{" "}
                        {getLabCampusLabel(l.lab_id, lang, l.campus)}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="ops-field">
                  <label
                    className="field-label"
                    htmlFor="coord-form-assistant"
                  >
                    {t("common.assistant")}
                  </label>
                  <select
                    id="coord-form-assistant"
                    className="ops-select"
                    value={assistantId}
                    onChange={(e) => {
                      setAssistantId(e.target.value);
                      setInteracted(true);
                      setServerError("");
                    }}
                    required
                  >
                    {assistants.map((a) => {
                      const statusKey = STATUS_LABEL_KEYS[a.status];
                      const inactiveNote =
                        a.status !== "ACTIVE"
                          ? ` · ${statusKey ? t(statusKey) : a.status}`
                          : "";
                      return (
                        <option key={a.assistant_id} value={a.assistant_id}>
                          {a.full_name} · Cat. {a.category}
                          {inactiveNote}
                        </option>
                      );
                    })}
                  </select>
                </div>
              </div>

              <div
                id="coord-assistant-context"
                className="apple-info-card"
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: "0.6rem",
                  padding: "0.85rem 0.95rem",
                }}
              >
                {!selectedAssistant ? (
                  <div className="ops-hint">
                    {t("coord.selectAssistantPrompt")}
                  </div>
                ) : (
                  <>
                    <div className="ops-band-head">
                      <div className="ops-inline-tags">
                        <span className="ops-cell-primary">
                          {selectedAssistant.full_name}
                        </span>
                        {selectedAssistant.status !== "ACTIVE" && (
                          <span className="ops-tag is-danger">
                            {STATUS_LABEL_KEYS[selectedAssistant.status]
                              ? t(
                                  STATUS_LABEL_KEYS[selectedAssistant.status]
                                )
                              : selectedAssistant.status}
                          </span>
                        )}
                      </div>
                      <span className="ops-kv-val">
                        {formatHours(assigned)} / {formatHours(cap)} h
                      </span>
                    </div>

                    <div
                      className="ops-progress-track"
                      role="progressbar"
                      aria-valuemin={0}
                      aria-valuemax={cap}
                      aria-valuenow={
                        validation.slotHours > 0 ? projected : assigned
                      }
                      aria-label={t("coord.progressAria")}
                    >
                      <div
                        className={`ops-progress-fill ${fillClass}`}
                        style={{
                          width: `${(validation.slotHours > 0 && cap > 0
                            ? Math.min(100, (projected / cap) * 100)
                            : pct
                          ).toFixed(1)}%`,
                        }}
                      />
                    </div>

                    <div className="ops-hint">
                      {validation.slotHours > 0
                        ? t("coord.progressWithShift", {
                            tag: formatWeekTag(validation.targetWeek),
                            proj: formatHours(projected),
                            cap: formatHours(cap),
                          })
                        : t("coord.progressAssigned", {
                            tag: formatWeekTag(validation.targetWeek),
                          })}
                    </div>

                    <div className="ops-band-label">{t("coord.availLabel")}</div>
                    <div className="ops-slot-list">
                      {(selectedAssistant.availability || []).length > 0 ? (
                        selectedAssistant.availability.map((block, index) => {
                          const shortDay =
                            shortWeekdays[block.weekday] ||
                            block.weekday_label.slice(0, 3);
                          const matchClass =
                            block.lab_id === labId ? "is-lab-match" : "";
                          const blockLab = labs.find(
                            (l) => l.lab_id === block.lab_id
                          );
                          const blockLabLabel = getLabDisplayName(
                            block.lab_id,
                            lang,
                            blockLab?.name
                          );
                          return (
                            <button
                              key={`${block.lab_id}-${block.weekday}-${index}`}
                              type="button"
                              className={`ops-slot-btn ${matchClass}`}
                              title={t("coord.availTooltip", {
                                day:
                                  fullWeekdays[block.weekday] ||
                                  block.weekday_label,
                              })}
                              onClick={() => {
                                const targetDate = nextDateForWeekday(
                                  block.weekday,
                                  displayedMonday
                                );
                                setDayDate(targetDate);
                                setStartTime(block.start_time);
                                setEndTime(block.end_time);
                                setInteracted(true);
                                setServerError("");
                              }}
                            >
                              <span>
                                {shortDay} {block.start_time}–{block.end_time}
                              </span>
                              <span className="ops-slot-lab">
                                {blockLabLabel}
                              </span>
                            </button>
                          );
                        })
                      ) : (
                        <span className="ops-hint">{t("coord.noAvail")}</span>
                      )}
                    </div>
                  </>
                )}
              </div>

              <div className="ops-field">
                <label className="field-label" htmlFor="coord-form-date">
                  {t("coord.shiftDate")}
                </label>
                <input
                  type="date"
                  id="coord-form-date"
                  className="ops-input"
                  value={dayDate}
                  onChange={(e) => {
                    setDayDate(e.target.value);
                    setInteracted(true);
                    setServerError("");
                  }}
                  required
                />
              </div>

              <div className="ops-field-row">
                <div className="ops-field">
                  <label className="field-label" htmlFor="coord-form-start">
                    {t("coord.start")}
                  </label>
                  <select
                    id="coord-form-start"
                    className="ops-select"
                    value={startTime}
                    onChange={(e) => {
                      setStartTime(e.target.value);
                      setInteracted(true);
                      setServerError("");
                    }}
                    required
                  >
                    {!START_TIME_OPTIONS.includes(startTime) && (
                      <option value={startTime}>{startTime}</option>
                    )}
                    {START_TIME_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="ops-field">
                  <label className="field-label" htmlFor="coord-form-end">
                    {t("coord.end")}
                  </label>
                  <select
                    id="coord-form-end"
                    className="ops-select"
                    value={endTime}
                    onChange={(e) => {
                      setEndTime(e.target.value);
                      setInteracted(true);
                      setServerError("");
                    }}
                    required
                  >
                    {!END_TIME_OPTIONS.includes(endTime) && (
                      <option value={endTime}>{endTime}</option>
                    )}
                    {END_TIME_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div
                id="coord-validation-area"
                className="coord-inline-checks"
                aria-live="polite"
              >
                {serverError && (
                  <div className="coord-inline-item is-error" role="alert">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <circle cx="12" cy="12" r="10" />
                      <line x1="12" y1="8" x2="12" y2="12" />
                      <line x1="12" y1="16" x2="12.01" y2="16" />
                    </svg>
                    <span>{serverError}</span>
                  </div>
                )}
                {interacted && validation.errors.length > 0
                  ? validation.errors.map((msg) => (
                      <div
                        key={msg}
                        className="coord-inline-item is-error"
                        role="status"
                      >
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <circle cx="12" cy="12" r="10" />
                          <line x1="15" y1="9" x2="9" y2="15" />
                          <line x1="9" y1="9" x2="15" y2="15" />
                        </svg>
                        <span>{msg}</span>
                      </div>
                    ))
                  : validation.hints.map((hint) => (
                      <div
                        key={hint.text}
                        className={`coord-inline-item ${
                          hint.kind === "warn" ? "is-info" : "is-ok"
                        }`}
                      >
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <polyline points="20 6 9 17 4 12" />
                        </svg>
                        <span>{hint.text}</span>
                      </div>
                    ))}
              </div>

              <details
                id="coord-advanced-disclosure"
                className="ops-disclosure-inline"
                open={showAdvanced || override}
                onToggle={(e) => setShowAdvanced(e.currentTarget.open)}
              >
                <summary>{t("coord.advanced")}</summary>
                <label
                  className="ops-check-row"
                  htmlFor="coord-form-override"
                >
                  <input
                    type="checkbox"
                    id="coord-form-override"
                    checked={override}
                    onChange={(e) => {
                      setOverride(e.target.checked);
                      setInteracted(true);
                      setServerError("");
                    }}
                  />
                  <span>{t("coord.overrideLabel")}</span>
                </label>
              </details>

              <button
                type="submit"
                id="coord-submit-btn"
                className="btn-cta-primary"
                style={{ width: "100%", justifyContent: "center" }}
                disabled={
                  submitting ||
                  (interacted && validation.errors.length > 0)
                }
              >
                <span id="coord-submit-label">
                  {submitting ? t("coord.assigning") : t("coord.assignBtn")}
                </span>
              </button>
            </form>
          </aside>
        </div>
      </div>
    </div>
  );
}
