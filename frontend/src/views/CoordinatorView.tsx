import { useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { ToastOptions } from "../components/ToastRegion";
import { useLanguage } from "../i18n/LanguageContext";
import {
  COORD_TAB_LABELS_BY_LANG,
  FULL_WEEKDAYS_MON_FIRST,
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
import { formatHours } from "../utils/format";

const STATUS_LABEL_KEYS: Record<string, TranslationKey> = {
  ACTIVE: "coord.status.ACTIVE",
  RESIGNED: "coord.status.RESIGNED",
  DISMISSED: "coord.status.DISMISSED",
};

const SHIFT_STATUS_LABEL_KEYS: Record<string, TranslationKey> = {
  SCHEDULED: "coord.shiftStatus.SCHEDULED",
  COMPLETED: "coord.shiftStatus.COMPLETED",
  UNCOVERED: "coord.shiftStatus.UNCOVERED",
};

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

    const surchargePct = data.tariff_policy?.surcharge_percent ?? 25;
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

  const [labFilter, setLabFilter] = useState<string>("ALL");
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
  const [interacted, setInteracted] = useState<boolean>(false);
  const [serverError, setServerError] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<"schedule" | "assign">("schedule");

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

  const filteredShifts = useMemo(
    () =>
      shifts
        .filter((s) => labFilter === "ALL" || s.lab_id === labFilter)
        .slice()
        .sort((a, b) => {
          if (a.day_date !== b.day_date) return a.day_date.localeCompare(b.day_date);
          if (a.start_time !== b.start_time)
            return a.start_time.localeCompare(b.start_time);
          return a.lab_id.localeCompare(b.lab_id);
        }),
    [shifts, labFilter]
  );

  const selectedAssistant = assistants.find(
    (a) => a.assistant_id === assistantId
  );

  const activeCoordLab = activeCoord?.assigned_lab_id
    ? labs.find((l) => l.lab_id === activeCoord.assigned_lab_id)
    : null;
  const subtitleText = activeCoord
    ? `${activeCoord.full_name} · ${
        activeCoordLab ? activeCoordLab.name : t("persona.coordination")
      }`
    : t("coord.subtitleFallback");

  const surchargePct = formatHours(data.tariff_policy?.surcharge_percent ?? 25);
  const weekTag = formatWeekTag(data.clock_iso_week);
  const tabLabels = COORD_TAB_LABELS_BY_LANG[lang];
  const shortWeekdays = SHORT_WEEKDAYS_MON_FIRST[lang];
  const fullWeekdays = FULL_WEEKDAYS_MON_FIRST[lang];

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

  const tabs = [
    {
      id: "schedule" as const,
      label: t("coord.weeklyCoverage"),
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
          aria-hidden="true"
        >
          <rect x="3" y="4" width="18" height="18" rx="2" />
          <line x1="16" y1="2" x2="16" y2="6" />
          <line x1="8" y1="2" x2="8" y2="6" />
          <line x1="3" y1="10" x2="21" y2="10" />
        </svg>
      ),
    },
    {
      id: "assign" as const,
      label: t("coord.assignTitle"),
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
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <line x1="12" y1="8" x2="12" y2="16" />
          <line x1="8" y1="12" x2="16" y2="12" />
        </svg>
      ),
    },
  ];

  return (
    <div className="fluent-shell">
      <div className="split-workspace">
        <section className="workspace-left">
          <div className="inline-stepper-bar">
            <ol className="stepper stepper-icons" aria-label={t("coord.title")}>
              {tabs.map((tab) => {
                const active = activeTab === tab.id;
                return (
                  <li key={tab.id} className="stepper-item">
                    <button
                      type="button"
                      className={`stepper-icon-btn ${active ? "is-active" : ""}`}
                      title={tab.label}
                      aria-label={tab.label}
                      aria-current={active ? "page" : undefined}
                      onClick={() => setActiveTab(tab.id)}
                    >
                      {tab.icon}
                      <span className="stepper-btn-label">{tab.label}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </div>

          {activeTab === "schedule" && (
            <div className="ops-workspace">
              <header className="ops-header">
                <h1 className="apple-heading" style={{ margin: 0 }}>
                  <span className="apple-heading-strong">{t("coord.title")}</span>
                  <span className="apple-heading-muted">{subtitleText}</span>
                </h1>
                <button
                  type="button"
                  className="btn-cta-primary"
                  style={{ height: "38px", padding: "0 1rem" }}
                  onClick={() => setActiveTab("assign")}
                >
                  <svg
                    width="15"
                    height="15"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <line x1="12" y1="5" x2="12" y2="19" />
                    <line x1="5" y1="12" x2="19" y2="12" />
                  </svg>
                  <span>{t("coord.assignBtn")}</span>
                </button>
              </header>

              <div className="apple-status-strip" style={{ margin: "-0.75rem 0 0" }}>
                <span className="apple-strip-item">
                  <span>{t("coord.weekTag", { tag: weekTag })}</span>
                </span>
                <span className="apple-strip-sep" aria-hidden="true" />
                <span className="apple-strip-item" id="coord-shift-count">
                  <span>
                    {filteredShifts.length}{" "}
                    {filteredShifts.length === 1
                      ? t("coord.shiftSingular")
                      : t("coord.shiftPlural")}
                  </span>
                </span>
              </div>

              <section
                className="ops-section"
                aria-label={t("coord.weeklyCoverageAria")}
              >
                <div
                  className="ops-filter-bar"
                  role="tablist"
                  aria-label={t("coord.filterAria")}
                >
                  {[
                    {
                      id: "ALL",
                      label: t("common.all"),
                      count: shifts.length,
                    },
                    ...labs.map((l) => ({
                      id: l.lab_id,
                      label: tabLabels[l.lab_id] || l.name || l.lab_id,
                      count: shifts.filter((s) => s.lab_id === l.lab_id).length,
                    })),
                  ].map((item) => {
                    const active = labFilter === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className={`ops-filter-tab ${active ? "is-active" : ""}`}
                        role="tab"
                        aria-selected={active}
                        onClick={() => setLabFilter(item.id)}
                      >
                        <span>{item.label}</span>
                        <span className="ops-filter-count">{item.count}</span>
                      </button>
                    );
                  })}
                </div>

                {filteredShifts.length === 0 ? (
                  <div id="coord-schedule-body" className="ops-empty">
                    {t("coord.noShiftsFilter")}
                  </div>
                ) : (
                  <div className="ops-table-wrap is-scrollable">
                    <table className="ops-table">
                      <thead>
                        <tr>
                          <th>{t("coord.table.dateTime")}</th>
                          <th>{t("common.lab")}</th>
                          <th>{t("common.assistant")}</th>
                          <th>{t("coord.table.conditions")}</th>
                        </tr>
                      </thead>
                      <tbody id="coord-schedule-body">
                        {filteredShifts.map((shift) => {
                          const asst = assistantById.get(shift.assistant_id);
                          const assistantName = asst
                            ? asst.full_name
                            : shift.assistant_id;
                          const shortDay =
                            shortWeekdays[shift.weekday] ||
                            shift.weekday_label.slice(0, 3);
                          const labFriendly =
                            tabLabels[shift.lab_id] ||
                            labs.find((l) => l.lab_id === shift.lab_id)?.name ||
                            shift.lab_id;
                          const shiftStatusKey =
                            SHIFT_STATUS_LABEL_KEYS[shift.status];
                          const statusTone =
                            shift.status === "COMPLETED"
                              ? "is-open"
                              : shift.status === "UNCOVERED"
                                ? "is-danger"
                                : "is-muted";

                          return (
                            <tr key={shift.shift_id}>
                              <td className="nowrap">
                                <span
                                  className="ops-cell-primary"
                                  style={{ fontVariantNumeric: "tabular-nums" }}
                                >
                                  {shortDay} {shift.day_date}
                                </span>
                                <span
                                  className="ops-time"
                                  style={{ marginLeft: "0.75rem" }}
                                >
                                  {shift.start_time}–{shift.end_time}
                                </span>
                              </td>
                              <td className="nowrap">
                                <span className="ops-cell-primary">
                                  {labFriendly}
                                </span>
                              </td>
                              <td>
                                <span>{assistantName}</span>
                              </td>
                              <td>
                                <div className="ops-inline-tags">
                                  {shift.qualifies_for_surcharge && (
                                    <span className="ops-tag is-accent">
                                      {t("coord.surchargePill", {
                                        pct: surchargePct,
                                      })}
                                    </span>
                                  )}
                                  {shift.accepted_outside_availability && (
                                    <span className="ops-tag is-warn">
                                      {t("coord.outsideAvailPill")}
                                    </span>
                                  )}
                                  {shift.status &&
                                    shift.status !== "SCHEDULED" && (
                                      <span
                                        className={`ops-status ${statusTone}`}
                                      >
                                        <span
                                          className="ops-status-sq"
                                          aria-hidden="true"
                                        />
                                        {shiftStatusKey
                                          ? t(shiftStatusKey)
                                          : shift.status}
                                      </span>
                                    )}
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          )}

          {activeTab === "assign" && (
            <div className="step-panel step1-vertical">
              <div className="step1-stack">
                <div className="apple-heading">
                  <span className="apple-heading-strong">
                    {t("coord.assignTitle")}
                  </span>
                  <span className="apple-heading-muted">
                    {t("coord.assignDesc")}
                  </span>
                </div>

                <form
                  id="coord-assign-form"
                  className="ops-form"
                  style={{ gap: "1.35rem" }}
                  noValidate
                  onSubmit={(e) => void handleSubmit(e)}
                >
                  {/* Row 1: Laboratory & Assistant */}
                  <div className="ops-field-row">
                    <div className="ops-field">
                      <label className="field-label" htmlFor="coord-form-lab">
                        {t("common.laboratory")}
                      </label>
                      <select
                        id="coord-form-lab"
                        className="ops-select"
                        value={labId}
                        onChange={(e) => {
                          setLabId(e.target.value);
                          setInteracted(true);
                          setServerError("");
                        }}
                        required
                      >
                        {labs.map((l) => (
                          <option key={l.lab_id} value={l.lab_id}>
                            {l.name} · {l.campus}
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

                  {/* Row 2: Assistant Capacity & Availability (Apple Info Card) */}
                  <div
                    id="coord-assistant-context"
                    className="apple-info-card"
                    style={{
                      display: "flex",
                      flexDirection: "column",
                      gap: "0.75rem",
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
                                      STATUS_LABEL_KEYS[
                                        selectedAssistant.status
                                      ]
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

                        <div
                          className="ops-band-label"
                          style={{ marginTop: "0.15rem" }}
                        >
                          {t("coord.availLabel")}
                        </div>
                        <div className="ops-slot-list">
                          {(selectedAssistant.availability || []).length > 0 ? (
                            selectedAssistant.availability.map(
                              (block, index) => {
                                const shortDay =
                                  shortWeekdays[block.weekday] ||
                                  block.weekday_label.slice(0, 3);
                                const matchClass =
                                  block.lab_id === labId ? "is-lab-match" : "";
                                const blockLabLabel =
                                  tabLabels[block.lab_id] || block.lab_id;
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
                                        data.clock_date
                                      );
                                      setDayDate(targetDate);
                                      setStartTime(block.start_time);
                                      setEndTime(block.end_time);
                                      setInteracted(true);
                                      setServerError("");
                                    }}
                                  >
                                    <span>
                                      {shortDay} {block.start_time}–
                                      {block.end_time}
                                    </span>
                                    <span className="ops-slot-lab">
                                      {blockLabLabel}
                                    </span>
                                  </button>
                                );
                              }
                            )
                          ) : (
                            <span className="ops-hint">
                              {t("coord.noAvail")}
                            </span>
                          )}
                        </div>
                      </>
                    )}
                  </div>

                  {/* Row 3: Date + Start + End on one clean horizontal line */}
                  <div className="ops-field-row-3">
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
                    <div className="ops-field">
                      <label className="field-label" htmlFor="coord-form-start">
                        {t("coord.start")}
                      </label>
                      <input
                        type="time"
                        id="coord-form-start"
                        className="ops-input"
                        value={startTime}
                        onChange={(e) => {
                          setStartTime(e.target.value);
                          setInteracted(true);
                          setServerError("");
                        }}
                        required
                      />
                    </div>
                    <div className="ops-field">
                      <label className="field-label" htmlFor="coord-form-end">
                        {t("coord.end")}
                      </label>
                      <input
                        type="time"
                        id="coord-form-end"
                        className="ops-input"
                        value={endTime}
                        onChange={(e) => {
                          setEndTime(e.target.value);
                          setInteracted(true);
                          setServerError("");
                        }}
                        required
                      />
                    </div>
                  </div>

                  {/* Row 4: Validation & Override */}
                  <div
                    id="coord-validation-area"
                    aria-live="polite"
                    style={{
                      display: "flex",
                      flexDirection: "column",
                      gap: "0.5rem",
                    }}
                  >
                    {serverError && (
                      <div className="ops-callout is-error" role="alert">
                        {serverError}
                      </div>
                    )}
                    {interacted && validation.errors.length > 0
                      ? validation.errors.map((msg) => (
                          <div
                            key={msg}
                            className="ops-callout is-error"
                            role="status"
                          >
                            {msg}
                          </div>
                        ))
                      : validation.hints.map((hint) => (
                          <div
                            key={hint.text}
                            className={`ops-callout ${
                              hint.kind === "warn" ? "is-warn" : "is-ok"
                            }`}
                          >
                            {hint.text}
                          </div>
                        ))}
                  </div>

                  <details
                    id="coord-advanced-disclosure"
                    className="ops-disclosure-inline"
                    open={override}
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

                  {/* Student-Style Footer */}
                  <div className="step-panel-footer step-footer-between">
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => setActiveTab("schedule")}
                    >
                      ← {t("coord.weeklyCoverage")}
                    </button>
                    <button
                      type="submit"
                      id="coord-submit-btn"
                      className="btn-cta-primary"
                      disabled={
                        submitting ||
                        (interacted && validation.errors.length > 0)
                      }
                    >
                      <span id="coord-submit-label">
                        {submitting
                          ? t("coord.assigning")
                          : t("coord.assignBtn")}
                      </span>
                    </button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
