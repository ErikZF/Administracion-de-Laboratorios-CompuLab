import { useEffect, useMemo, useRef, useState } from "react";
import { apiClient } from "../api/client";
import type { ToastOptions } from "../components/ToastRegion";
import { useLanguage } from "../i18n/LanguageContext";
import {
  LAB_ROOM_LABELS_BY_LANG,
  MONTHS_SHORT,
  WEEKDAYS_SUNDAY_FIRST,
  type Language,
  type TranslateFn,
} from "../i18n/translations";
import type {
  LabDTO,
  MachineDTO,
  ReservationDTO,
  StateSnapshotResponse,
} from "../types/api";
import { formatHours } from "../utils/format";

const MAX_WEEKLY_HOURS = 6;

const BENCH_COLUMNS_LEFT = ["A", "B", "C", "D"];
const BENCH_COLUMNS_RIGHT = ["G", "H", "J", "K"];
const BENCH_COLUMNS = [...BENCH_COLUMNS_LEFT, ...BENCH_COLUMNS_RIGHT];

interface SlotWindow {
  dayDate: string;
  startMin: number;
  endMin: number;
  startTime: string;
  endTime: string;
}

interface BenchMeta {
  benchCode: string;
  rowNum: number;
  colLetter: string;
  accessType: string;
  spec1: string;
  spec2: string;
}

function getLocalTodayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getLocalNowMinutes(): number {
  const now = new Date();
  return now.getHours() * 60 + now.getMinutes();
}

function timeToMinutes(hhmm: string | null): number | null {
  if (typeof hhmm !== "string" || !/^\d{2}:\d{2}$/.test(hhmm)) return null;
  const [h, m] = hhmm.split(":").map(Number);
  if (h < 0 || h > 23 || m < 0 || m > 59) return null;
  return h * 60 + m;
}

function minutesToTime(totalMinutes: number): string {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, totalMinutes));
  const h = String(Math.floor(clamped / 60)).padStart(2, "0");
  const m = String(clamped % 60).padStart(2, "0");
  return `${h}:${m}`;
}

function parseIsoDateUtc(isoDateStr: string | null): Date | null {
  if (typeof isoDateStr !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(isoDateStr))
    return null;
  const [y, m, d] = isoDateStr.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return Number.isNaN(dt.getTime()) ? null : dt;
}

function formatContextDate(isoDateStr: string | null, lang: Language): string {
  const dt = parseIsoDateUtc(isoDateStr);
  if (!dt) return isoDateStr || "";
  const wd = WEEKDAYS_SUNDAY_FIRST[lang][dt.getUTCDay()];
  const mon = MONTHS_SHORT[lang][dt.getUTCMonth()];
  const day = dt.getUTCDate();
  return lang === "es" ? `${wd}, ${day} ${mon}` : `${wd}, ${mon} ${day}`;
}

function formatShortDate(isoDateStr: string | null, lang: Language): string {
  const dt = parseIsoDateUtc(isoDateStr);
  if (!dt) return isoDateStr || "";
  const mon = MONTHS_SHORT[lang][dt.getUTCMonth()];
  const day = dt.getUTCDate();
  return lang === "es" ? `${day} ${mon}` : `${mon} ${day}`;
}

function getIsoWeek(isoDateStr: string | null): [number, number] | null {
  const dt = parseIsoDateUtc(isoDateStr);
  if (!dt) return null;
  const dayNum = dt.getUTCDay() || 7;
  dt.setUTCDate(dt.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(dt.getUTCFullYear(), 0, 1));
  const weekNo = Math.ceil(((dt.getTime() - yearStart.getTime()) / 86400000 + 1) / 7);
  return [dt.getUTCFullYear(), weekNo];
}

function sameIsoWeek(a: [number, number] | null, b: [number, number] | null): boolean {
  return Boolean(a && b && a[0] === b[0] && a[1] === b[1]);
}

function formatDurationHuman(minutes: number, t: TranslateFn): string {
  const mins = Number(minutes || 0);
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  const hrUnit = h === 1 ? t("student.hrSingular") : t("student.hrPlural");
  if (h === 0) return `${m} min`;
  if (m === 0) return `${h} ${hrUnit} 00 min`;
  return `${h} ${t("student.hrSingular")} ${m} min`;
}

function getLabDisplayName(
  lab: LabDTO | undefined | null,
  lang: Language,
  t: TranslateFn
): string {
  if (!lab) return t("common.laboratory");
  return (
    LAB_ROOM_LABELS_BY_LANG[lang][lab.lab_id] ||
    `${lab.campus || t("student.building")} • ${lab.name}`
  );
}

function getSlotWindow(
  dayDate: string | null,
  startTime: string | null,
  durationMinutes: number
): SlotWindow | null {
  const startMin = timeToMinutes(startTime);
  if (!dayDate || startMin === null || !durationMinutes) return null;
  return {
    dayDate,
    startMin,
    endMin: startMin + durationMinutes,
    startTime: startTime!,
    endTime: minutesToTime(startMin + durationMinutes),
  };
}

function intervalsOverlap(
  aStart: number,
  aEnd: number,
  bStart: number,
  bEnd: number
): boolean {
  return aStart < bEnd && bStart < aEnd;
}

function isMachineBusyForWindow(
  machineId: string,
  state: StateSnapshotResponse,
  slotWin: SlotWindow | null
): boolean {
  if (!slotWin) return false;
  return state.reservations.some((r) => {
    if (r.machine_id !== machineId) return false;
    if (r.status !== "ACTIVE" && r.status !== "CHECKED_IN") return false;
    if (r.day_date !== slotWin.dayDate) return false;
    const rStart = timeToMinutes(r.start_time);
    const rEnd = timeToMinutes(r.end_time);
    if (rStart === null || rEnd === null) return false;
    return intervalsOverlap(slotWin.startMin, slotWin.endMin, rStart, rEnd);
  });
}

function isLabCoveredByShift(
  labId: string,
  state: StateSnapshotResponse,
  slotWin: SlotWindow | null
): boolean {
  if (!slotWin) return false;
  return state.shifts.some((s) => {
    if (s.lab_id !== labId || s.status !== "SCHEDULED") return false;
    if (s.day_date !== slotWin.dayDate) return false;
    const sStart = timeToMinutes(s.start_time);
    const sEnd = timeToMinutes(s.end_time);
    if (sStart === null || sEnd === null) return false;
    return slotWin.startMin >= sStart && slotWin.endMin <= sEnd;
  });
}

function getActiveReservation(
  state: StateSnapshotResponse,
  studentId: string
): ReservationDTO | undefined {
  return state.reservations.find(
    (r) =>
      r.student_id === studentId &&
      (r.status === "ACTIVE" || r.status === "CHECKED_IN")
  );
}

function getWeeklyHoursUsed(
  state: StateSnapshotResponse,
  studentId: string,
  targetDate: string | null
): number {
  const targetWeek = getIsoWeek(targetDate || state.clock_date);
  if (!targetWeek) return 0;
  return state.reservations
    .filter((r) => {
      if (r.student_id !== studentId) return false;
      if (
        r.status === "CANCELLED_BY_STUDENT" ||
        r.status === "RELEASED_NO_SHOW" ||
        r.status === "CANCELLED_BY_SYSTEM"
      )
        return false;
      return sameIsoWeek(getIsoWeek(r.day_date), targetWeek);
    })
    .reduce((sum, r) => sum + Number(r.duration_hours || 0), 0);
}

function getBenchMetadata(
  labMachines: MachineDTO[],
  machineId: string | null,
  t: TranslateFn
): BenchMeta {
  const idx = labMachines.findIndex((m) => m.machine_id === machineId);
  const safeIdx = idx >= 0 ? idx : 0;
  const targetLabId = labMachines[safeIdx]?.lab_id;
  const rowNum = Math.floor(safeIdx / 8) + 1;
  const colLetter = BENCH_COLUMNS[safeIdx % 8] || "A";
  const benchCode =
    targetLabId === "LAB-C1" ||
    targetLabId === "LAB-C2" ||
    targetLabId === "LAB-SJ1" ||
    targetLabId === "LAB-SJ2"
      ? String(safeIdx + 1).padStart(2, "0")
      : `${rowNum}${colLetter}`;
  return {
    benchCode,
    rowNum,
    colLetter,
    accessType: t("student.accessStandard"),
    spec1: t("student.spec1Standard"),
    spec2: t("student.spec2"),
  };
}

function suggestSlotForLab(
  state: StateSnapshotResponse,
  labId: string,
  dayDate: string
): { startTime: string; durationMinutes: number } {
  const clockDate = state.clock_date;
  const clockMin = timeToMinutes(state.clock_time.slice(0, 5)) ?? 8 * 60;
  const isToday = dayDate === clockDate;
  const minAllowedStart = isToday ? Math.ceil(clockMin / 30) * 30 : 7 * 60;

  const dayShifts = state.shifts
    .filter(
      (s) => s.lab_id === labId && s.day_date === dayDate && s.status === "SCHEDULED"
    )
    .sort(
      (a, b) =>
        (timeToMinutes(a.start_time) ?? 0) - (timeToMinutes(b.start_time) ?? 0)
    );

  for (const s of dayShifts) {
    const sStart = timeToMinutes(s.start_time);
    const sEnd = timeToMinutes(s.end_time);
    if (sStart === null || sEnd === null) continue;
    const candidateStart = Math.max(sStart, minAllowedStart);
    if (candidateStart + 60 <= sEnd) {
      return { startTime: minutesToTime(candidateStart), durationMinutes: 60 };
    }
    if (candidateStart + 30 <= sEnd) {
      return { startTime: minutesToTime(candidateStart), durationMinutes: 30 };
    }
  }
  return { startTime: "09:00", durationMinutes: 60 };
}

interface StudentViewProps {
  data: StateSnapshotResponse;
  selectedPersonaId: string;
  selectedLabId: string | null;
  onRefresh: () => Promise<void>;
  onToast: (message: string, options?: ToastOptions) => void;
}

export function StudentView({
  data,
  selectedPersonaId,
  selectedLabId,
  onRefresh,
  onToast,
}: StudentViewProps) {
  const { lang, t } = useLanguage();
  const studentId = useMemo(() => {
    const students = data.students || [];
    return (
      students.find((s) => s.student_id === selectedPersonaId)?.student_id ||
      students[0]?.student_id ||
      ""
    );
  }, [data.students, selectedPersonaId]);

  const defaultLabId = useMemo(() => {
    const labs = data.labs || [];
    if (selectedLabId && labs.some((l) => l.lab_id === selectedLabId)) {
      return selectedLabId;
    }
    return labs.find((l) => l.is_open_now)?.lab_id || labs[0]?.lab_id || "";
  }, [data.labs, selectedLabId]);

  const [labId, setLabId] = useState<string>(defaultLabId);
  const [dayDate, setDayDate] = useState<string>(() => {
    const localToday = getLocalTodayIso();
    return data.clock_date > localToday ? data.clock_date : localToday;
  });
  const [startTime, setStartTime] = useState<string>(() => {
    const localToday = getLocalTodayIso();
    const initDate = data.clock_date > localToday ? data.clock_date : localToday;
    if (initDate === localToday) {
      const nextSlot = Math.max(7 * 60, Math.min(20 * 60, Math.ceil(getLocalNowMinutes() / 30) * 30));
      return minutesToTime(nextSlot);
    }
    return suggestSlotForLab(data, defaultLabId, initDate).startTime;
  });
  const [durationMinutes, setDurationMinutes] = useState<number>(() => {
    return suggestSlotForLab(data, defaultLabId, data.clock_date).durationMinutes;
  });
  const [machineId, setMachineId] = useState<string | null>(null);
  const [activeStep, setActiveStep] = useState<number>(1);
  const [timeTouched, setTimeTouched] = useState(false);
  const [interacted, setInteracted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const timelineTrackRef = useRef<HTMLDivElement | null>(null);
  const timelineDragRef = useRef<{
    mode: "move" | "start" | "end";
    originStartMin: number;
    originDuration: number;
    originClientX: number;
    rangeStartMin: number;
    rangeEndMin: number;
  } | null>(null);
  const [isDraggingInterval, setIsDraggingInterval] = useState(false);

  // Sync labId only when global selectedLabId actually changes (e.g., from command palette)
  const prevSelectedLabIdRef = useRef<string | null>(selectedLabId);
  useEffect(() => {
    if (selectedLabId === prevSelectedLabIdRef.current) return;
    prevSelectedLabIdRef.current = selectedLabId;
    if (selectedLabId && data.labs.some((l) => l.lab_id === selectedLabId)) {
      setLabId(selectedLabId);
      setTimeTouched(false);
    }
  }, [selectedLabId, data.labs]);

  // Reset to Step 1 and clear selection/error when persona changes
  const [labMenuOpen, setLabMenuOpen] = useState(false);
  const labDropdownRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!labMenuOpen) return;
    const handleOutside = (e: MouseEvent) => {
      if (
        labDropdownRef.current &&
        !labDropdownRef.current.contains(e.target as Node)
      ) {
        setLabMenuOpen(false);
      }
    };
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setLabMenuOpen(false);
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, [labMenuOpen]);

  useEffect(() => {
    setActiveStep(1);
    setMachineId(null);
    setLabMenuOpen(false);
    setSubmitError(null);
  }, [studentId]);

  // Recompute suggested slot when untampered or clock changes
  useEffect(() => {
    if (!timeTouched && labId) {
      const localToday = getLocalTodayIso();
      if (dayDate === localToday) {
        const nextSlot = Math.max(
          7 * 60,
          Math.min(20 * 60, Math.ceil(getLocalNowMinutes() / 30) * 30)
        );
        setStartTime(minutesToTime(nextSlot));
        setDurationMinutes(60);
        return;
      }
      const suggested = suggestSlotForLab(data, labId, dayDate);
      setStartTime(suggested.startTime);
      setDurationMinutes(suggested.durationMinutes);
    }
  }, [data, labId, dayDate, timeTouched]);

  const slotWin = useMemo(
    () => getSlotWindow(dayDate, startTime, durationMinutes),
    [dayDate, startTime, durationMinutes]
  );

  // Clear selected machine only if it becomes invalid or busy for the active lab/window
  useEffect(() => {
    if (!machineId) return;
    const labMachines = data.machines.filter((m) => m.lab_id === labId);
    const sel = labMachines.find((m) => m.machine_id === machineId);
    const unavailable =
      !sel ||
      sel.status !== "IN_SERVICE" ||
      isMachineBusyForWindow(sel.machine_id, data, slotWin);
    if (unavailable) {
      setMachineId(null);
    }
  }, [data, labId, machineId, slotWin]);

  const activeRes = getActiveReservation(data, studentId);
  const currentLab = data.labs.find((l) => l.lab_id === labId);
  const labMachines = data.machines.filter((m) => m.lab_id === labId);
  const endTime = slotWin?.endTime || "--:--";

  const validation = useMemo(() => {
    if (activeRes) {
      return {
        valid: false,
        message: t("student.val.alreadyActive"),
      };
    }
    if (!slotWin) {
      return {
        valid: false,
        message: t("student.val.invalidSlot"),
      };
    }
    const clockMin = timeToMinutes(data.clock_time.slice(0, 5)) ?? 0;
    if (
      slotWin.dayDate < data.clock_date ||
      (slotWin.dayDate === data.clock_date && slotWin.startMin < clockMin)
    ) {
      return {
        valid: false,
        message: t("student.val.pastSlot"),
      };
    }
    const machine = data.machines.find((m) => m.machine_id === machineId);
    if (!machine || machine.lab_id !== labId) {
      return { valid: false, message: t("student.val.noMachine") };
    }
    if (machine.status !== "IN_SERVICE") {
      return {
        valid: false,
        message: t("student.val.machineOos"),
      };
    }
    if (isMachineBusyForWindow(machine.machine_id, data, slotWin)) {
      return {
        valid: false,
        message: t("student.val.machineBusy"),
      };
    }
    return { valid: true, message: null as string | null };
  }, [activeRes, slotWin, data, durationMinutes, studentId, labId, machineId, t]);

  const handleConfirmReservation = async () => {
    setInteracted(true);
    if (!validation.valid || !machineId || !slotWin) {
      setSubmitError(validation.message);
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      await apiClient.reserveMachine({
        student_id: studentId,
        lab_id: labId,
        machine_id: machineId,
        day_date: dayDate,
        start_time: startTime,
        end_time: slotWin.endTime,
      });
      setSubmitting(false);
      setInteracted(false);
      setActiveStep(3);
      await onRefresh();
      onToast(t("student.toast.booked"), { kind: "success" });
    } catch (err) {
      setSubmitting(false);
      setSubmitError(
        err instanceof Error ? err.message : t("student.toast.bookError")
      );
    }
  };

  const handleCheckIn = async (resId: string) => {
    try {
      await apiClient.checkinReservation({ reservation_id: resId });
      await onRefresh();
      onToast(t("student.toast.checkedIn"), { kind: "success" });
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("student.toast.checkInError"),
        { kind: "error" }
      );
    }
  };

  const handleCancel = async (resId: string) => {
    setCancelling(true);
    try {
      await apiClient.cancelReservation({ reservation_id: resId });
      setCancelling(false);
      setSubmitError(null);
      if (activeStep === 3) setActiveStep(2);
      await onRefresh();
      onToast(t("student.toast.cancelled"), { kind: "info" });
    } catch (err) {
      setCancelling(false);
      onToast(
        err instanceof Error ? err.message : t("student.toast.cancelError"),
        { kind: "error" }
      );
    }
  };

  const handleComplete = async (resId: string) => {
    setCompleting(true);
    try {
      await apiClient.completeReservation({ reservation_id: resId });
      setCompleting(false);
      setSubmitError(null);
      if (activeStep === 3) setActiveStep(2);
      await onRefresh();
      onToast(t("student.toast.completed"), { kind: "success" });
    } catch (err) {
      setCompleting(false);
      onToast(
        err instanceof Error ? err.message : t("student.toast.completeError"),
        { kind: "error" }
      );
    }
  };

  const student = (data.students || []).find((s) => s.student_id === studentId);
  const researcherName =
    student?.full_name || t("student.researcherFallback");
  const weeklyUsed = getWeeklyHoursUsed(data, studentId, dayDate);

  const steps = [
    {
      step: 1,
      title: t("student.step1"),
      icon: (
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <rect x="3" y="4" width="18" height="17" rx="2" />
          <path d="M8 2v4M16 2v4M3 10h18" />
        </svg>
      ),
    },
    {
      step: 2,
      title: t("student.step2"),
      icon: (
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <rect x="3" y="4" width="7" height="7" rx="1.5" />
          <rect x="14" y="4" width="7" height="7" rx="1.5" />
          <rect x="3" y="14" width="7" height="7" rx="1.5" />
          <rect x="14" y="14" width="7" height="7" rx="1.5" />
        </svg>
      ),
    },
    {
      step: 3,
      title: t("student.step4"),
      icon: (
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 13l4 4L19 7" />
        </svg>
      ),
    },
  ];

  const renderStep1 = () => {
    const localTodayIso = getLocalTodayIso();
    const todayIso = data.clock_date > localTodayIso ? data.clock_date : localTodayIso;
    const clockMin =
      todayIso === localTodayIso
        ? getLocalNowMinutes()
        : (timeToMinutes(data.clock_time.slice(0, 5)) ?? 0);

    // Standard full-day schedule for every lab: 07:00 – 21:00 (28 half-hour slots)
    const rangeStartMin = 7 * 60;
    const rangeEndMin = 21 * 60;
    const totalRangeMin = rangeEndMin - rangeStartMin;
    const slotCount = Math.round(totalRangeMin / 30);

    const dayShifts = (data.shifts || []).filter(
      (s) => s.lab_id === labId && s.day_date === dayDate && s.status === "SCHEDULED"
    );
    const enforceShiftCoverage = dayShifts.length > 0;

    const timelineSlots = Array.from({ length: slotCount }, (_, idx) => {
      const slotStart = rangeStartMin + idx * 30;
      const isPast = dayDate === todayIso && slotStart < clockMin;
      const slotWin30 = getSlotWindow(dayDate, minutesToTime(slotStart), 30);
      const hasAssistant = !enforceShiftCoverage || isLabCoveredByShift(labId, data, slotWin30);
      const isOpen = !isPast && hasAssistant;
      return { slotStart, isOpen, isPast };
    });

    const hasAnyOpenSlot = timelineSlots.some((s) => s.isOpen);

    // Helper: validate & apply a candidate [startMin, durationMin] interval within 07:00-21:00
    const isValidInterval = (candStartMin: number, candDurMin: number): boolean => {
      if (candDurMin < 30 || candDurMin % 30 !== 0) {
        return false;
      }
      if (candStartMin < rangeStartMin || candStartMin + candDurMin > rangeEndMin) {
        return false;
      }
      if (dayDate === todayIso && candStartMin < clockMin) {
        return false;
      }
      if (enforceShiftCoverage) {
        const win = getSlotWindow(dayDate, minutesToTime(candStartMin), candDurMin);
        if (!isLabCoveredByShift(labId, data, win)) {
          return false;
        }
      }
      return true;
    };

    const applyInterval = (nextStartMin: number, nextDurMin: number) => {
      const nextStartStr = minutesToTime(nextStartMin);
      setStartTime(nextStartStr);
      setDurationMinutes(nextDurMin);
      setTimeTouched(true);
      setSubmitError(null);
    };

    const currentStartMin = timeToMinutes(startTime) ?? rangeStartMin;
    const currentEndMin = currentStartMin + durationMinutes;
    const isCurrentValid = isValidInterval(currentStartMin, durationMinutes);

    // Count available benches for the currently selected interval
    const totalInService = labMachines.filter((m) => m.status === "IN_SERVICE").length;
    const availableCount = isCurrentValid
      ? labMachines.filter(
          (m) => m.status === "IN_SERVICE" && !isMachineBusyForWindow(m.machine_id, data, slotWin)
        ).length
      : 0;

    // Bar positioning percentages on the timeline track
    const clampedBarStart = Math.max(rangeStartMin, Math.min(rangeEndMin - 30, currentStartMin));
    const clampedBarEnd = Math.max(clampedBarStart + 30, Math.min(rangeEndMin, currentEndMin));
    const barLeftPct = ((clampedBarStart - rangeStartMin) / totalRangeMin) * 100;
    const barWidthPct = ((clampedBarEnd - clampedBarStart) / totalRangeMin) * 100;

    // Pointer drag handlers for the interactive interval bar & handles
    const beginIntervalDrag = (
      e: React.PointerEvent<HTMLElement>,
      mode: "move" | "start" | "end"
    ) => {
      if (!hasAnyOpenSlot) return;
      e.preventDefault();
      e.stopPropagation();

      timelineDragRef.current = {
        mode,
        originStartMin: currentStartMin,
        originDuration: durationMinutes,
        originClientX: e.clientX,
        rangeStartMin,
        rangeEndMin,
      };
      setIsDraggingInterval(true);

      const onPointerMove = (moveEvent: PointerEvent) => {
        const drag = timelineDragRef.current;
        const track = timelineTrackRef.current;
        if (!drag || !track) return;

        const rect = track.getBoundingClientRect();
        if (rect.width <= 0) return;

        const deltaPx = moveEvent.clientX - drag.originClientX;
        const totalMins = drag.rangeEndMin - drag.rangeStartMin;
        const rawDeltaMin = (deltaPx / rect.width) * totalMins;
        const snappedDelta = Math.round(rawDeltaMin / 30) * 30;

        if (drag.mode === "move") {
          const candStart = Math.max(
            drag.rangeStartMin,
            Math.min(drag.rangeEndMin - drag.originDuration, drag.originStartMin + snappedDelta)
          );
          if (isValidInterval(candStart, drag.originDuration)) {
            applyInterval(candStart, drag.originDuration);
          }
        } else if (drag.mode === "end") {
          const maxDur = drag.rangeEndMin - drag.originStartMin;
          const candDur = Math.max(
            30,
            Math.min(maxDur, drag.originDuration + snappedDelta)
          );
          if (isValidInterval(drag.originStartMin, candDur)) {
            applyInterval(drag.originStartMin, candDur);
          }
        } else if (drag.mode === "start") {
          const fixedEnd = drag.originStartMin + drag.originDuration;
          const candStart = Math.max(
            drag.rangeStartMin,
            Math.min(fixedEnd - 30, drag.originStartMin + snappedDelta)
          );
          const candDur = fixedEnd - candStart;
          if (isValidInterval(candStart, candDur)) {
            applyInterval(candStart, candDur);
          }
        }
      };

      const onPointerUp = () => {
        timelineDragRef.current = null;
        setIsDraggingInterval(false);
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("pointerup", onPointerUp);
      };

      window.addEventListener("pointermove", onPointerMove);
      window.addEventListener("pointerup", onPointerUp);
    };

    // Keyboard handler for accessible start/end interval slider handles
    const handleIntervalHandleKeyDown = (
      e: React.KeyboardEvent<HTMLSpanElement>,
      mode: "start" | "end"
    ) => {
      if (!hasAnyOpenSlot) return;
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      e.stopPropagation();

      const deltaMin = e.key === "ArrowRight" ? 30 : -30;
      if (mode === "start") {
        const fixedEnd = currentStartMin + durationMinutes;
        const candStart = Math.max(
          rangeStartMin,
          Math.min(fixedEnd - 30, currentStartMin + deltaMin)
        );
        const candDur = fixedEnd - candStart;
        if (candStart !== currentStartMin && isValidInterval(candStart, candDur)) {
          applyInterval(candStart, candDur);
        }
      } else {
        const maxDur = rangeEndMin - currentStartMin;
        const candDur = Math.max(
          30,
          Math.min(maxDur, durationMinutes + deltaMin)
        );
        if (candDur !== durationMinutes && isValidInterval(currentStartMin, candDur)) {
          applyInterval(currentStartMin, candDur);
        }
      }
    };

    // Click a 30-min block on the timeline to place start time there
    const handleTimelineSlotClick = (slotStart: number) => {
      if (isValidInterval(slotStart, durationMinutes)) {
        applyInterval(slotStart, durationMinutes);
        return;
      }
      const remaining = rangeEndMin - slotStart;
      const clampedDur = Math.max(30, Math.floor(remaining / 30) * 30);
      if (isValidInterval(slotStart, clampedDur)) {
        applyInterval(slotStart, clampedDur);
      }
    };

    const handlePickDate = (nextIso: string) => {
      if (!nextIso || nextIso < todayIso) return;
      setDayDate(nextIso);
      setSubmitError(null);
      let nextStartMin = currentStartMin;
      if (nextIso === todayIso && nextStartMin < clockMin) {
        const rounded = Math.ceil(clockMin / 30) * 30;
        nextStartMin = Math.max(rangeStartMin, Math.min(rangeEndMin - durationMinutes, rounded));
      } else if (nextStartMin < rangeStartMin || nextStartMin + durationMinutes > rangeEndMin) {
        nextStartMin = 8 * 60;
      }
      const nextStartStr = minutesToTime(nextStartMin);
      setStartTime(nextStartStr);
    };

    // Clean 2-hour ruler ticks for 07:00–21:00 (07:00, 09:00, ..., 19:00, 21:00)
    const tickStep = 4; // 4 half-hour slots = 2 hours
    const timelineTicks = Array.from({ length: slotCount }, (_, idx) => {
      const min = rangeStartMin + idx * 30;
      const isTooCloseToEnd = slotCount - idx <= 2;
      const showLabel = idx === 0 || (!isTooCloseToEnd && idx % tickStep === 0);
      return { idx, min, showLabel };
    });

    const activeDurationLabel =
      durationMinutes < 60
        ? `${durationMinutes} min`
        : durationMinutes % 60 === 0
          ? `${durationMinutes / 60} h`
          : `${(durationMinutes / 60).toFixed(1)} h`;
    const barCaption =
      barWidthPct < 18
        ? activeDurationLabel
        : `${minutesToTime(currentStartMin)}–${minutesToTime(currentEndMin)}`;

    return (
      <div className="step-panel step1-vertical">
        <div className="step-panel-head">
          <div className="apple-heading">
            <span className="apple-heading-strong">
              {t("student.step1Title")}
            </span>
            <span className="apple-heading-muted">
              {t("student.step1Subtitle")}
            </span>
          </div>
        </div>

        <div className="step1-stack">
          {/* 1. Choosing Lab */}
          <div className="step1-section">
            <span className="field-label" id="step1-lab-label">
              {t("student.labRoom")}
            </span>
            <div className="lab-dropdown" ref={labDropdownRef}>
              {(() => {
                const selectedLab = (data.labs || []).find(
                  (l) => l.lab_id === labId
                );
                const selectedFull = getLabDisplayName(selectedLab, lang, t);
                const selectedParts = selectedFull.split("•").map((p) => p.trim());
                const selectedCampus =
                  selectedParts.length > 1
                    ? selectedParts[0]
                    : selectedLab?.campus || "";
                const selectedRoom =
                  selectedParts.length > 1
                    ? selectedParts.slice(1).join(" · ")
                    : selectedFull;

                return (
                  <>
                    <button
                      type="button"
                      id="step1-lab-select"
                      className={`lab-dropdown-trigger ${
                        labMenuOpen ? "is-open" : ""
                      }`}
                      aria-haspopup="listbox"
                      aria-expanded={labMenuOpen}
                      aria-labelledby="step1-lab-label step1-lab-select"
                      onClick={() => setLabMenuOpen((prev) => !prev)}
                    >
                      <span className="lab-dropdown-trigger-main">
                        <span
                          className={`lab-picker-dot ${
                            selectedLab?.is_open_now ? "is-open" : ""
                          }`}
                          aria-hidden="true"
                        />
                        <span className="lab-dropdown-name">{selectedRoom}</span>
                        {selectedCampus && (
                          <span className="lab-dropdown-campus">
                            {selectedCampus}
                          </span>
                        )}
                      </span>
                      <svg
                        className={`lab-dropdown-chevron ${
                          labMenuOpen ? "is-open" : ""
                        }`}
                        width="16"
                        height="16"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <polyline points="6 9 12 15 18 9" />
                      </svg>
                    </button>

                    {labMenuOpen && (
                      <div
                        className="lab-dropdown-menu"
                        role="listbox"
                        aria-labelledby="step1-lab-label"
                      >
                        {(data.labs || []).map((lab) => {
                          const isSelected = lab.lab_id === labId;
                          const fullLabel = getLabDisplayName(lab, lang, t);
                          const parts = fullLabel.split("•").map((p) => p.trim());
                          const campusLabel =
                            parts.length > 1 ? parts[0] : lab.campus;
                          const roomName =
                            parts.length > 1
                              ? parts.slice(1).join(" · ")
                              : fullLabel;
                          return (
                            <button
                              key={lab.lab_id}
                              type="button"
                              role="option"
                              aria-selected={isSelected}
                              className={`lab-dropdown-option ${
                                isSelected ? "is-selected" : ""
                              }`}
                              onClick={() => {
                                setLabMenuOpen(false);
                                if (lab.lab_id === labId) return;
                                setLabId(lab.lab_id);
                                setSubmitError(null);
                                if (!timeTouched) {
                                  const suggested = suggestSlotForLab(
                                    data,
                                    lab.lab_id,
                                    dayDate
                                  );
                                  setStartTime(suggested.startTime);
                                  setDurationMinutes(suggested.durationMinutes);
                                }
                                setMachineId(null);
                              }}
                            >
                              <span className="lab-dropdown-option-left">
                                <span
                                  className={`lab-picker-dot ${
                                    lab.is_open_now ? "is-open" : ""
                                  }`}
                                  aria-hidden="true"
                                />
                                <span className="lab-dropdown-option-name">
                                  {roomName}
                                </span>
                                <span className="lab-dropdown-campus">
                                  {campusLabel}
                                </span>
                              </span>
                              {isSelected && (
                                <svg
                                  className="lab-dropdown-check"
                                  width="15"
                                  height="15"
                                  viewBox="0 0 24 24"
                                  fill="none"
                                  stroke="currentColor"
                                  strokeWidth="2.6"
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                  aria-hidden="true"
                                >
                                  <polyline points="20 6 9 17 4 12" />
                                </svg>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          </div>

          {/* 2. Choosing Day (Clean full-width calendar date picker — click anywhere to open) */}
          <div className="step1-section">
            <label className="field-label" htmlFor="step1-date-input">
              {t("student.date")}
            </label>
            <input
              id="step1-date-input"
              type="date"
              className="date-picker-input"
              min={todayIso}
              value={dayDate < todayIso ? todayIso : dayDate}
              onClick={(e) => {
                try {
                  e.currentTarget.showPicker?.();
                } catch {
                  // Ignore if browser restricts programmatic picker open
                }
              }}
              onChange={(e) => handlePickDate(e.target.value)}
              aria-label={t("student.date")}
            />
          </div>

          {/* 3. Choosing Time Interval (Start + Duration in one bar) */}
          <div className="step1-section">
            <div className="interval-header-inline">
              <label className="field-label">
                {lang === "es" ? "Horario" : "Time"}
              </label>
              {hasAnyOpenSlot && (
                <div className="interval-inline-meta">
                  <span className="interval-time-val-sm">
                    {minutesToTime(currentStartMin)} &rarr; {minutesToTime(currentEndMin)}
                  </span>
                  <span className="interval-dur-tag">{activeDurationLabel}</span>
                  <span className="interval-avail-readout">
                    <span className={`interval-avail-dot ${availableCount > 0 ? "is-ok" : "is-none"}`} aria-hidden="true" />
                    <span>
                      {availableCount}/{totalInService}
                    </span>
                  </span>
                </div>
              )}
            </div>

            {hasAnyOpenSlot ? (
              <div
                className={`interval-timeline-wrap ${isDraggingInterval ? "is-dragging" : ""}`}
                id="step1-interval-picker"
              >
                <div
                  ref={timelineTrackRef}
                  className="interval-timeline-track"
                  role="group"
                  aria-label={lang === "es" ? "Selector de intervalo horario" : "Time interval selector"}
                >
                  <div
                    className="interval-slots-grid"
                    style={{ gridTemplateColumns: `repeat(${slotCount}, minmax(0, 1fr))` }}
                  >
                    {timelineSlots.map(({ slotStart, isOpen }) => (
                      <button
                        key={slotStart}
                        type="button"
                        disabled={!isOpen}
                        className={`interval-slot-cell ${isOpen ? "is-open" : "is-closed"}`}
                        title={
                          isOpen
                            ? `${minutesToTime(slotStart)} – ${minutesToTime(slotStart + 30)}`
                            : lang === "es"
                              ? "Cerrado"
                              : "Closed"
                        }
                        onClick={() => handleTimelineSlotClick(slotStart)}
                      />
                    ))}
                  </div>

                  {isCurrentValid && (
                    <div
                      className="interval-selection-bar"
                      style={{
                        left: `${barLeftPct}%`,
                        width: `${barWidthPct}%`,
                      }}
                      onPointerDown={(e) => beginIntervalDrag(e, "move")}
                      title={
                        lang === "es"
                          ? "Arrastra para mover o ajusta los bordes"
                          : "Drag to move or resize edges"
                      }
                    >
                      <span
                        className="interval-handle is-left"
                        role="slider"
                        tabIndex={0}
                        aria-label={lang === "es" ? "Ajustar hora de inicio" : "Adjust start time"}
                        aria-valuemin={0}
                        aria-valuemax={slotCount}
                        aria-valuenow={Math.round((currentStartMin - rangeStartMin) / 30)}
                        aria-valuetext={minutesToTime(currentStartMin)}
                        onPointerDown={(e) => beginIntervalDrag(e, "start")}
                        onKeyDown={(e) => handleIntervalHandleKeyDown(e, "start")}
                      />
                      <span className="interval-bar-caption">
                        {barCaption}
                      </span>
                      <span
                        className="interval-handle is-right"
                        role="slider"
                        tabIndex={0}
                        aria-label={lang === "es" ? "Ajustar duración" : "Adjust duration"}
                        aria-valuemin={0}
                        aria-valuemax={slotCount}
                        aria-valuenow={Math.round((currentEndMin - rangeStartMin) / 30)}
                        aria-valuetext={minutesToTime(currentEndMin)}
                        onPointerDown={(e) => beginIntervalDrag(e, "end")}
                        onKeyDown={(e) => handleIntervalHandleKeyDown(e, "end")}
                      />
                    </div>
                  )}
                </div>

                <div
                  className="interval-ticks-row"
                  style={{ gridTemplateColumns: `repeat(${slotCount}, minmax(0, 1fr))` }}
                  aria-hidden="true"
                >
                  {timelineTicks.map((tk) => (
                    <span key={tk.idx} className="interval-tick-label">
                      {tk.showLabel ? minutesToTime(tk.min) : ""}
                    </span>
                  ))}
                  <span className="interval-tick-end">{minutesToTime(rangeEndMin)}</span>
                </div>

                <p className="interval-hint">
                  {lang === "es"
                    ? "Clic para inicio · Arrastra los bordes."
                    : "Click to set start · Drag edges to resize."}
                </p>
              </div>
            ) : (
              <div className="time-empty-state">
                {t("student.noOpenSessions", {
                  date: formatShortDate(dayDate, lang),
                })}
              </div>
            )}
          </div>
        </div>

        <div className="step-panel-footer step1-vertical-footer">
          <button
            type="button"
            className="btn-cta-primary"
            disabled={!isCurrentValid}
            onClick={() => setActiveStep(2)}
          >
            {t("student.continueWorkstation")}
          </button>
        </div>
      </div>
    );
  };

  const renderBenchTile = (
    m: MachineDTO,
    monitor: "top" | "bottom" | "left" | "right" = "top"
  ) => {
    const meta = getBenchMetadata(labMachines, m.machine_id, t);
    const effectiveWin = activeRes ? null : slotWin;
    const isMine = Boolean(activeRes && activeRes.machine_id === m.machine_id);
    const isOos = m.status === "OUT_OF_SERVICE";
    const isBusy =
      !isMine && !isOos && isMachineBusyForWindow(m.machine_id, data, effectiveWin);
    const isOccupied = isOos || isBusy;
    const isSelected = !activeRes && !isOccupied && m.machine_id === machineId;
    const isLockedByActive = Boolean(activeRes) && !isMine && !isOccupied;
    const isDisabled = isMine || isOccupied;

    const stateClasses = [
      isMine ? "is-mine" : "",
      isOccupied ? "is-occupied" : "",
      isSelected ? "is-selected" : "",
      isLockedByActive ? "is-locked" : "",
    ]
      .filter(Boolean)
      .join(" ");

    const statusText = isMine
      ? t("student.statusMine")
      : isOos
      ? t("student.statusMaintenance")
      : isBusy
      ? t("student.statusReserved")
      : isSelected
      ? t("student.statusSelected")
      : t("student.statusAvailable");

    const lockedHint =
      activeRes?.status === "CHECKED_IN"
        ? t("student.step2LockedCheckedIn")
        : t("student.step2LockedActive");

    return (
      <button
        key={m.machine_id}
        type="button"
        className={`bench-tile ${stateClasses}`}
        aria-label={`${t("student.benchPrefix", { code: meta.benchCode })}, ${statusText}`}
        aria-pressed={isSelected}
        aria-disabled={isLockedByActive || undefined}
        title={isLockedByActive ? lockedHint : undefined}
        disabled={isDisabled}
        onClick={() => {
          if (isDisabled) return;
          if (isLockedByActive) {
            onToast(lockedHint, { kind: "info" });
            return;
          }
          setMachineId(m.machine_id);
          setInteracted(true);
          setSubmitError(null);
        }}
      >
        <span
          className={`bench-monitor-bar is-${monitor}`}
          aria-hidden="true"
        />
        <span className="bench-top-row">
          <span className="bench-id">{meta.benchCode}</span>
          {isOccupied ? (
            <svg
              className="bench-lock-icon"
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
          ) : isSelected || isMine ? (
            <svg
              className="bench-check-icon"
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <polyline points="20 6 9 17 4 12" />
            </svg>
          ) : (
            <span className="bench-status-dot" aria-hidden="true" />
          )}
        </span>
      </button>
    );
  };

  const renderFloorplan = () => {
    if (!labMachines.length) {
      return (
        <div className="empty-state">
          <p>{t("student.noMachines")}</p>
        </div>
      );
    }

    if (labId === "LAB-C2") {
      // B3 - Lab Azul (20 equipos):
      // Strict 3-column architectural layout matching lab_azul.html + right-wall Entry doorway
      const leftWall = labMachines.slice(0, 5);
      const topWall = labMachines.slice(5, 8);
      const table1Top = labMachines.slice(8, 11);
      const table1Bottom = labMachines.slice(11, 14);
      const table2Top = labMachines.slice(14, 17);
      const table2Bottom = labMachines.slice(17, 20);

      return (
        <div className="floorplan-stage floorplan-b3 floorplan-azul-clean" id="floorplan-stage">
          <div className="azul-room-grid">
            {/* Architectural right-wall doorway opening aligned between Mesa 1 & Mesa 2 */}
            <div className="azul-entry-door" aria-label={t("student.entryGate")}>
              <span className="azul-entry-label">
                <svg
                  width="13"
                  height="13"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <line x1="19" y1="12" x2="5" y2="12" />
                  <polyline points="12 19 5 12 12 5" />
                </svg>
                <span>{t("student.entryGate")}</span>
              </span>
              <svg
                className="azul-door-swing"
                width="48"
                height="76"
                viewBox="0 0 48 76"
                fill="none"
                aria-hidden="true"
              >
                <rect className="door-wall-mask" x="44" y="10" width="6" height="56" />
                <rect className="door-jamb" x="43" y="7" width="5" height="4" />
                <rect className="door-jamb" x="43" y="65" width="5" height="4" />
                <path
                  className="door-arc"
                  d="M 46 14 A 48 48 0 0 0 -2 66"
                  strokeWidth="1.25"
                  strokeDasharray="3 3"
                />
                <line
                  className="door-leaf"
                  x1="46"
                  y1="66"
                  x2="-2"
                  y2="66"
                  strokeWidth="2.2"
                  strokeLinecap="square"
                />
              </svg>
            </div>

            {/* Zone 1: Flush Left Wall Bench (01-05) */}
            <section className="azul-wall-col" aria-label={t("student.leftWall")}>
              <div className="azul-wall-bench">
                <div className="azul-wall-stack">
                  {leftWall.map((m) => renderBenchTile(m, "left"))}
                </div>
              </div>
              <span className="azul-wall-label-v" aria-hidden="true">
                {t("student.leftWall")}
              </span>
            </section>

            {/* Zone 2: Flush Top Wall Bench (06-08) + Main Walkway */}
            <div className="azul-center-col">
              <section className="azul-top-wall-section" aria-label={t("student.topWall")}>
                <div className="azul-top-bench">
                  <div className="table-3-row">
                    {topWall.map((m) => renderBenchTile(m, "top"))}
                  </div>
                </div>
                <div className="azul-top-label" aria-hidden="true">
                  <span className="hairline-rule" />
                  <span>{t("student.topWall")}</span>
                  <span className="hairline-rule" />
                </div>
              </section>
              <div className="azul-walkway-zone" aria-label={t("student.mainWalkway")}>
                <span>{t("student.mainWalkway")}</span>
              </div>
            </div>

            {/* Zone 3: Unified Island Tables (Mesa 1 & Mesa 2) */}
            <div className="azul-tables-col">
              <section className="double-table-h" aria-label={t("student.tableLabel", { n: 1 })}>
                <div className="table-3-row">
                  {table1Top.map((m) => renderBenchTile(m, "bottom"))}
                </div>
                <div className="table-spine-h" aria-hidden="true">
                  <span className="spine-pin" />
                  <span className="hairline-label">{t("student.tableLabel", { n: 1 })}</span>
                  <span className="spine-pin" />
                </div>
                <div className="table-3-row">
                  {table1Bottom.map((m) => renderBenchTile(m, "top"))}
                </div>
              </section>

              <section className="double-table-h" aria-label={t("student.tableLabel", { n: 2 })}>
                <div className="table-3-row">
                  {table2Top.map((m) => renderBenchTile(m, "bottom"))}
                </div>
                <div className="table-spine-h" aria-hidden="true">
                  <span className="spine-pin" />
                  <span className="hairline-label">{t("student.tableLabel", { n: 2 })}</span>
                  <span className="spine-pin" />
                </div>
                <div className="table-3-row">
                  {table2Bottom.map((m) => renderBenchTile(m, "top"))}
                </div>
              </section>
            </div>
          </div>
        </div>
      );
    }

    if (labId === "LAB-C1" || labId === "LAB-SJ1") {
      // B3 - Lab Rojo (24 equipos, 4 mesas) & Campus San Carlos (18 equipos, 3 mesas):
      // Vertical double-sided tables (3 computers per side, 6 per table) | Entry on left wall
      const tableCount = Math.ceil(labMachines.length / 6);
      const tables = Array.from({ length: tableCount }, (_, idx) => {
        const base = idx * 6;
        return {
          num: idx + 1,
          left: labMachines.slice(base, base + 3),
          right: labMachines.slice(base + 3, base + 6),
        };
      });

      return (
        <div
          className="floorplan-stage floorplan-b3 floorplan-rojo-clean"
          id="floorplan-stage"
        >
          <div className="rojo-room-shell">
            {/* Architectural left-wall doorway opening aligned with central aisle */}
            <div className="rojo-entry-door" aria-label={t("student.entryGate")}>
              <svg
                className="rojo-door-swing"
                width="48"
                height="76"
                viewBox="0 0 48 76"
                fill="none"
                aria-hidden="true"
              >
                <rect className="door-wall-mask" x="-2" y="10" width="6" height="56" />
                <rect className="door-jamb" x="0" y="7" width="5" height="4" />
                <rect className="door-jamb" x="0" y="65" width="5" height="4" />
                <path
                  className="door-arc"
                  d="M 2 14 A 48 48 0 0 1 50 66"
                  strokeWidth="1.25"
                  strokeDasharray="3 3"
                />
                <line
                  className="door-leaf"
                  x1="2"
                  y1="66"
                  x2="50"
                  y2="66"
                  strokeWidth="2.2"
                  strokeLinecap="square"
                />
              </svg>
              <span className="rojo-entry-label">
                <span>{t("student.entryGate")}</span>
                <svg
                  width="13"
                  height="13"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <line x1="5" y1="12" x2="19" y2="12" />
                  <polyline points="12 5 19 12 12 19" />
                </svg>
              </span>
            </div>

            <div className="rojo-room-grid">
              {tables.map((tbl) => (
                <section
                  key={tbl.num}
                  className="double-table-v"
                  aria-label={t("student.tableLabel", { n: tbl.num })}
                >
                  <div className="table-3-col">
                    {tbl.left.map((m) => renderBenchTile(m, "right"))}
                  </div>
                  <div className="table-hairline-v" aria-hidden="true">
                    <span className="hairline-rule-v" />
                    <span className="hairline-label-v">
                      {t("student.tableLabel", { n: tbl.num })}
                    </span>
                    <span className="hairline-rule-v" />
                  </div>
                  <div className="table-3-col">
                    {tbl.right.map((m) => renderBenchTile(m, "left"))}
                  </div>
                </section>
              ))}
            </div>
          </div>
        </div>
      );
    }

    if (labId === "LAB-SJ2") {
      // B3 - Tierra Media (32 equipos):
      // Classroom layout — all desktops single-sided facing right toward the whiteboard:
      // Top row: 3 vertical single tables (7, 8, 8) | Bottom row: 3 vertical single tables (3, 3, 3) | Whiteboard on right wall | Entry at bottom-left
      const t1 = labMachines.slice(0, 7);
      const t2 = labMachines.slice(7, 15);
      const t3 = labMachines.slice(15, 23);
      const b1 = labMachines.slice(23, 26);
      const b2 = labMachines.slice(26, 29);
      const b3 = labMachines.slice(29, 32);

      return (
        <div
          className="floorplan-stage floorplan-b3 floorplan-tm floorplan-tm-clean"
          id="floorplan-stage"
        >
          <div className="tm-room-shell">
            {/* Architectural bottom-left doorway matching B3 Second Floor Tierra Media */}
            <div className="tm-entry-door" aria-label={t("student.entryGate")}>
              <span className="tm-entry-label">
                <svg
                  width="13"
                  height="13"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <line x1="12" y1="19" x2="12" y2="5" />
                  <polyline points="5 12 12 5 19 12" />
                </svg>
                <span>{t("student.entryGate")}</span>
              </span>
              <svg
                className="tm-door-swing"
                width="76"
                height="48"
                viewBox="0 0 76 48"
                fill="none"
                aria-hidden="true"
              >
                <rect className="door-wall-mask" x="10" y="44" width="56" height="6" />
                <rect className="door-jamb" x="7" y="43" width="4" height="5" />
                <rect className="door-jamb" x="65" y="43" width="4" height="5" />
                <path
                  className="door-arc"
                  d="M 66 46 A 48 48 0 0 0 14 -2"
                  strokeWidth="1.25"
                  strokeDasharray="3 3"
                />
                <line
                  className="door-leaf"
                  x1="14"
                  y1="46"
                  x2="14"
                  y2="-2"
                  strokeWidth="2.2"
                  strokeLinecap="square"
                />
              </svg>
            </div>

            <div className="tm-room-grid">
            <div className="tm-tables-area">
              <div className="tm-top-row">
                {[
                  { num: 1, items: t1, hasEmptySlot: true },
                  { num: 2, items: t2, hasEmptySlot: false },
                  { num: 3, items: t3, hasEmptySlot: false },
                ].map((tbl) => (
                  <section
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("student.tableLabel", { n: tbl.num })}
                  >
                    <div className="table-8-col">
                      {tbl.items.map((m) => renderBenchTile(m, "right"))}
                      {tbl.hasEmptySlot && <span className="tm-empty-slot" aria-hidden="true" />}
                    </div>
                    <div className="table-hairline-v" aria-hidden="true">
                      <span className="hairline-rule-v" />
                      <span className="hairline-label-v">
                        {t("student.tableLabel", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </section>
                ))}
              </div>

              <div className="tm-bottom-row">
                {[
                  { num: 4, items: b1 },
                  { num: 5, items: b2 },
                  { num: 6, items: b3 },
                ].map((tbl) => (
                  <section
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("student.tableLabel", { n: tbl.num })}
                  >
                    <div className="table-3-col">
                      {tbl.items.map((m) => renderBenchTile(m, "right"))}
                    </div>
                    <div className="table-hairline-v" aria-hidden="true">
                      <span className="hairline-rule-v" />
                      <span className="hairline-label-v">
                        {t("student.tableLabel", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </section>
                ))}
              </div>
            </div>

            <div className="tm-whiteboard" aria-hidden="true">
              <span>{t("student.whiteboard")}</span>
            </div>
          </div>
          </div>
        </div>
      );
    }

    const totalRows = Math.max(1, Math.ceil(labMachines.length / 8));

    return (
      <div className="floorplan-stage" id="floorplan-stage">
        <div className="floorplan-front-bar">
          <span>{t("student.entranceBar")}</span>
        </div>

        <div className="bench-area">
          <div className="bench-col-headers" aria-hidden="true">
            <span className="row-num-spacer" />
            <div className="bench-cluster-labels">
              {BENCH_COLUMNS_LEFT.map((col) => (
                <span key={col}>{col}</span>
              ))}
            </div>
            <div className="bench-aisle-label">{t("student.aisle")}</div>
            <div className="bench-cluster-labels">
              {BENCH_COLUMNS_RIGHT.map((col) => (
                <span key={col}>{col}</span>
              ))}
            </div>
            <span className="row-num-spacer" />
          </div>

          <div className="bench-grid">
            {Array.from({ length: totalRows }).map((_, r) => {
              const rowNum = r + 1;
              const rowSlice = labMachines.slice(r * 8, r * 8 + 8);
              const rightHasMachines = rowSlice.slice(4, 8).some(Boolean);

              return (
                <div
                  key={rowNum}
                  className="bench-row"
                  role="group"
                  aria-label={t("student.rowLabel", { row: rowNum })}
                >
                  <span className="row-num mono" aria-hidden="true">
                    {rowNum}
                  </span>
                  <div className="bench-cluster">
                    {[0, 1, 2, 3].map((c) => {
                      const m = rowSlice[c];
                      return m ? (
                        renderBenchTile(m)
                      ) : (
                        <span
                          key={`sp-l-${rowNum}-${c}`}
                          className="bench-spacer"
                          aria-hidden="true"
                        />
                      );
                    })}
                  </div>
                  <div className="bench-aisle" aria-hidden="true" />
                  {rightHasMachines ? (
                    <div className="bench-cluster">
                      {[4, 5, 6, 7].map((c) => {
                        const m = rowSlice[c];
                        return m ? (
                          renderBenchTile(m)
                        ) : (
                          <span
                            key={`sp-r-${rowNum}-${c}`}
                            className="bench-spacer"
                            aria-hidden="true"
                          />
                        );
                      })}
                    </div>
                  ) : (
                    <div className="bench-bay-block" aria-hidden="true">
                      {t("student.storageBay")}
                    </div>
                  )}
                  <span className="row-num mono" aria-hidden="true">
                    {rowNum}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="floorplan-rear-bar" aria-hidden="true">
          <span>{t("student.rearBar")}</span>
        </div>
      </div>
    );
  };

  const renderConfirmStep = () => {
    if (activeRes) {
      const resLab = data.labs.find((l) => l.lab_id === activeRes.lab_id);
      const resMachines = data.machines.filter(
        (m) => m.lab_id === activeRes.lab_id
      );
      const resMeta = getBenchMetadata(resMachines, activeRes.machine_id, t);
      const isCheckedIn = activeRes.status === "CHECKED_IN";
      return (
        <div className="step-panel converged-card">
          <div className="step-panel-head">
            <div className="apple-heading">
              <span className="apple-heading-strong">
                {t("student.activeBookingTitle")}
              </span>
              <span className="apple-heading-muted">
                {isCheckedIn
                  ? t("student.checkedInReady")
                  : t("student.confirmedReady")}
              </span>
            </div>
          </div>

          <div className={`apple-selected-card ${isCheckedIn ? "is-checked-in" : ""}`}>
            <div className="apple-card-main">
              <span className="apple-eyebrow is-green">
                {isCheckedIn
                  ? t("student.activeSession")
                  : t("student.statusReserved")}
              </span>
              <div className="apple-card-title">
                {t("student.benchPrefix", { code: resMeta.benchCode })}
              </div>
              <div className="apple-card-desc">
                {getLabDisplayName(resLab, lang, t)}
              </div>
            </div>
            <div className="apple-card-right">
              <div className="apple-card-price">
                {formatHours(activeRes.duration_hours)}{" "}
                {Number(activeRes.duration_hours) === 1
                  ? t("student.hrSingular")
                  : t("student.hrPlural")}
              </div>
              <div>{formatContextDate(activeRes.day_date, lang)}</div>
              <div>
                {activeRes.start_time} – {activeRes.end_time}
              </div>
            </div>
          </div>

          <div className="apple-info-card">
            <div className="apple-info-row">
              <span>{t("student.researcher")}</span>
              <strong>{researcherName}</strong>
            </div>
            <div className="apple-info-row">
              <span>{t("student.safetyClearance")}</span>
              <strong>{t("student.verified")}</strong>
            </div>
          </div>

          <div className="step-panel-footer step-footer-between">
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setActiveStep(2)}
            >
              {t("student.viewFloorplan")}
            </button>
            <div className="converged-actions">
              {isCheckedIn ? (
                <button
                  type="button"
                  className="btn-cta-secondary"
                  id="btn-complete-reservation"
                  disabled={completing}
                  onClick={() => void handleComplete(activeRes.reservation_id)}
                >
                  {completing
                    ? t("student.completing")
                    : t("student.endSession")}
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-cta-secondary"
                    id="btn-cancel-reservation"
                    disabled={cancelling}
                    onClick={() => void handleCancel(activeRes.reservation_id)}
                  >
                    {cancelling
                      ? t("student.cancelling")
                      : t("student.cancelBooking")}
                  </button>
                  {!activeRes.is_no_show_now && (
                    <button
                      type="button"
                      className="btn-cta-primary"
                      id="btn-checkin-reservation"
                      onClick={() => void handleCheckIn(activeRes.reservation_id)}
                    >
                      {t("student.checkInNow")}
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      );
    }

    if (!machineId) {
      return (
        <div className="step-panel converged-card">
          <div className="step-panel-head">
            <div className="apple-heading">
              <span className="apple-heading-strong">
                {t("student.finalReviewTitle")}
              </span>
              <span className="apple-heading-muted">
                {t("student.finalReviewSubtitle")}
              </span>
            </div>
          </div>

          <div className="apple-helper-box">
            <div className="apple-helper-content">
              <div className="apple-helper-title">
                {lang === "es"
                  ? "Ninguna estación seleccionada"
                  : "No workstation selected"}
              </div>
              <div className="apple-helper-body">
                {lang === "es"
                  ? "Elige una estación en el Paso 2 para continuar."
                  : "Select a workstation in Step 2 to continue."}
              </div>
            </div>
            <svg
              className="apple-helper-icon"
              width="17"
              height="17"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="16" x2="12" y2="12" />
              <line x1="12" y1="8" x2="12.01" y2="8" />
            </svg>
          </div>

          <div className="step-panel-footer">
            <button
              type="button"
              className="btn-cta-primary"
              onClick={() => setActiveStep(2)}
            >
              {lang === "es" ? "Ir al Paso 2" : "Go to Step 2"}
            </button>
          </div>
        </div>
      );
    }

    const meta = getBenchMetadata(labMachines, machineId, t);
    const alertMessage =
      submitError || (interacted && !validation.valid ? validation.message : null);

    return (
      <div className="step-panel converged-card">
        <div className="step-panel-head">
          <div className="apple-heading">
            <span className="apple-heading-strong">
              {t("student.finalReviewTitle")}
            </span>
            <span className="apple-heading-muted">
              {t("student.finalReviewSubtitle")}
            </span>
          </div>
        </div>

        <div className="apple-status-strip">
          <span className="apple-strip-item">
            <svg
              width="15"
              height="15"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
              <polyline points="22 4 12 14.01 9 11.01" />
            </svg>
            <span>{t("student.safetyVerified")}</span>
          </span>
          <span className="apple-strip-sep" aria-hidden="true" />
          <span className="apple-strip-item">
            <svg
              width="15"
              height="15"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <circle cx="12" cy="12" r="10" />
              <polyline points="12 6 12 12 16 14" />
            </svg>
            <span>
              {t("student.weeklyUsed", {
                used: formatHours(weeklyUsed),
                max: MAX_WEEKLY_HOURS,
              })}
            </span>
          </span>
        </div>

        <div className="apple-selected-card">
          <div className="apple-card-main">
            <span className="apple-eyebrow">
              {t("student.selected")}
            </span>
            <div className="apple-card-title">
              {t("student.benchPrefix", { code: meta.benchCode })}
            </div>
            <div className="apple-card-desc">
              {getLabDisplayName(currentLab, lang, t)}
            </div>
          </div>
          <div className="apple-card-right">
            <div className="apple-card-price">
              {formatDurationHuman(durationMinutes, t)}
            </div>
            <div>{formatContextDate(dayDate, lang)}</div>
            <div>
              {startTime || "--:--"} – {endTime}
            </div>
          </div>
        </div>

        <div className="apple-info-card">
          <div className="apple-info-row">
            <span>{t("student.researcher")}</span>
            <strong>{researcherName}</strong>
          </div>
          <div className="apple-info-row">
            <span>{t("student.benchAccess")}</span>
            <strong>{t("student.included")}</strong>
          </div>
        </div>

        <div className="apple-helper-box">
          <div className="apple-helper-content">
            <div className="apple-helper-title">
              {t("student.checkinWindowTitle")}
            </div>
            <div className="apple-helper-body">
              {t("student.checkinWindowBody")}
            </div>
          </div>
          <svg
            className="apple-helper-icon"
            width="17"
            height="17"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.9"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="16" x2="12" y2="12" />
            <line x1="12" y1="8" x2="12.01" y2="8" />
          </svg>
        </div>

        {alertMessage && (
          <div className="summary-alert" role="alert">
            {alertMessage}
          </div>
        )}

        <div className="step-panel-footer step-footer-between">
          <button
            type="button"
            className="btn-ghost"
            onClick={() => setActiveStep(2)}
          >
            {t("student.changeWorkstation")}
          </button>
          <button
            type="button"
            className="btn-cta-primary"
            id="btn-submit-reservation"
            disabled={submitting || !validation.valid}
            onClick={() => void handleConfirmReservation()}
          >
            {submitting
              ? t("student.confirming")
              : t("student.confirmWorkstation")}
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="fluent-shell">
      <div className="split-workspace">
        <section
          className="workspace-left"
          aria-label={t("student.workspaceAria")}
        >
          <div className="inline-stepper-bar">
            <ol
              className="stepper stepper-icons"
              aria-label={t("student.stepsAria")}
            >
              {steps.map((s) => {
                const active = s.step === activeStep;
                return (
                  <li key={s.step} className="stepper-item">
                    <button
                      type="button"
                      className={`stepper-icon-btn ${active ? "is-active" : ""}`}
                      title={s.title}
                      aria-label={s.title}
                      aria-current={active ? "step" : undefined}
                      onClick={() => setActiveStep(s.step)}
                    >
                      {s.icon}
                      <span className="stepper-btn-label">{s.title}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </div>

          {activeStep === 1 && renderStep1()}
          {activeStep === 2 && (
            <div className="floorplan-card">
              <div className="floorplan-card-head">
                <div className="apple-heading apple-heading-sm">
                  <span className="apple-heading-strong">
                    {t("student.step2Title")}
                  </span>
                  <span className="apple-heading-muted">
                    {activeRes
                      ? activeRes.status === "CHECKED_IN"
                        ? t("student.step2LockedCheckedIn")
                        : t("student.step2LockedActive")
                      : t("student.step2Subtitle")}
                  </span>
                </div>
                <div
                  className="multi-cue-legend"
                  aria-label={t("student.legendAria")}
                >
                  <div className="legend-item">
                    <span className="legend-box is-available" aria-hidden="true">
                      <span className="legend-dot" />
                    </span>
                    <span>{t("student.legendAvailable")}</span>
                  </div>
                  <div className="legend-item">
                    <span className="legend-box is-selected" aria-hidden="true">
                      <svg
                        width="11"
                        height="11"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="3.2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <polyline points="20 6 9 17 4 12" />
                      </svg>
                    </span>
                    <span>{t("student.legendSelected")}</span>
                  </div>
                  <div className="legend-item">
                    <span className="legend-box is-occupied" aria-hidden="true">
                      <svg
                        width="11"
                        height="11"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.4"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                        <path d="M7 11V7a5 5 0 0 1 10 0v4" />
                      </svg>
                    </span>
                    <span>{t("student.legendReserved")}</span>
                  </div>
                </div>
              </div>
              {renderFloorplan()}
              <div className="step-panel-footer step-footer-between">
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setActiveStep(1)}
                >
                  ← {t("student.step1")}
                </button>
                <button
                  type="button"
                  className="btn-cta-primary"
                  disabled={!activeRes && !machineId}
                  onClick={() => setActiveStep(3)}
                >
                  {activeRes
                    ? t("student.yourBookingTitle").replace(/\.$/, "")
                    : !machineId
                    ? t("student.builderSelectBenchCta")
                    : `${t("student.step4")} →`}
                </button>
              </div>
            </div>
          )}
          {activeStep === 3 && renderConfirmStep()}
        </section>
      </div>
    </div>
  );
}
