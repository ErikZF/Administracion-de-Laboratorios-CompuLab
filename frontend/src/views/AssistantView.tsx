import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { apiClient } from "../api/client";
import { LabFloorplan, type MonitorEdge } from "../components/LabFloorplan";
import type { ToastOptions } from "../components/ToastRegion";
import { useLanguage } from "../i18n/LanguageContext";
import type {
  AssistantDTO,
  AttendanceAction,
  AttendanceRecordDTO,
  MachineDTO,
  ShiftDTO,
  StateSnapshotResponse,
} from "../types/api";
import {
  getLabCampusLabel,
  getLabDisplayName,
  getShortWeekdayFromIso,
} from "../utils/format";

type AssistantTab = "ops" | "stations" | "history";

function formatIsoTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  return String(iso).replace("T", " ").slice(0, 16);
}

function formatIsoTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const str = String(iso);
  const tIdx = str.indexOf("T");
  return tIdx >= 0 ? str.slice(tIdx + 1, tIdx + 6) : str.slice(0, 5);
}

function formatIsoDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return String(iso).slice(0, 10);
}

function formatMachineCode(code: string | null | undefined): string {
  if (!code) return "";
  const match = String(code).match(/^[A-Z0-9]+-PC(\d+)$/i);
  if (match) return `PC-${match[1]}`;
  return String(code);
}

function compareShiftsAsc(a: ShiftDTO, b: ShiftDTO): number {
  if (a.day_date !== b.day_date) return a.day_date.localeCompare(b.day_date);
  if (a.start_time !== b.start_time) return a.start_time.localeCompare(b.start_time);
  return a.shift_id.localeCompare(b.shift_id);
}

interface ShiftContext {
  openRecord: AttendanceRecordDTO | null;
  targetShift: ShiftDTO | null;
  isCurrentShift: boolean;
}

function toMinutes(hhmm: string | null | undefined): number | null {
  if (!hhmm) return null;
  const parts = String(hhmm).slice(0, 5).split(":").map(Number);
  if (parts.length !== 2 || parts.some(Number.isNaN)) return null;
  return parts[0] * 60 + parts[1];
}

function resolveShiftContext(
  data: StateSnapshotResponse,
  assistantId: string
): ShiftContext {
  const shifts = (data.shifts || [])
    .filter((s) => s.assistant_id === assistantId)
    .sort(compareShiftsAsc);

  const openRecord =
    (data.attendance_records || []).find(
      (r) => r.assistant_id === assistantId && !r.is_closed
    ) || null;

  if (openRecord) {
    const matchedShift =
      shifts.find((s) => s.shift_id === openRecord.shift_id) || null;
    return {
      openRecord,
      targetShift: matchedShift,
      isCurrentShift: true,
    };
  }

  const scheduled = shifts.filter((s) => s.status === "SCHEDULED");
  const currentShift =
    scheduled.find(
      (s) =>
        s.day_date === data.clock_date &&
        s.start_time <= data.clock_time &&
        data.clock_time < s.end_time
    ) || null;

  if (currentShift) {
    return {
      openRecord: null,
      targetShift: currentShift,
      isCurrentShift: true,
    };
  }

  const nextShift =
    scheduled.find(
      (s) =>
        s.day_date > data.clock_date ||
        (s.day_date === data.clock_date && s.end_time > data.clock_time)
    ) || null;

  return {
    openRecord: null,
    targetShift: nextShift,
    isCurrentShift: false,
  };
}

function resolveAssistantLabId(
  data: StateSnapshotResponse,
  assistant: AssistantDTO | null,
  shiftCtx: ShiftContext,
  fallbackLabId: string | null
): string {
  if (shiftCtx.openRecord) return shiftCtx.openRecord.lab_id;
  if (shiftCtx.targetShift) return shiftCtx.targetShift.lab_id;
  if (assistant?.availability?.length) return assistant.availability[0].lab_id;
  return fallbackLabId || data.labs?.[0]?.lab_id || "";
}

interface AssistantViewProps {
  data: StateSnapshotResponse;
  selectedPersonaId: string;
  selectedLabId: string | null;
  onRefresh: () => Promise<void>;
  onToast: (message: string, options?: ToastOptions) => void;
}

export function AssistantView({
  data,
  selectedPersonaId,
  selectedLabId,
  onRefresh,
  onToast,
}: AssistantViewProps) {
  const { lang, t } = useLanguage();
  const [activeTab, setActiveTab] = useState<AssistantTab>("ops");
  const [pendingAction, setPendingAction] = useState(false);

  const assistants = data.assistants || [];
  const labsById = useMemo(
    () => new Map((data.labs || []).map((l) => [l.lab_id, l])),
    [data.labs]
  );

  const assistantId = useMemo(() => {
    if (assistants.some((a) => a.assistant_id === selectedPersonaId)) {
      return selectedPersonaId;
    }
    return (
      assistants.find((a) => a.status === "ACTIVE")?.assistant_id ||
      assistants[0]?.assistant_id ||
      ""
    );
  }, [assistants, selectedPersonaId]);

  const assistant =
    assistants.find((a) => a.assistant_id === assistantId) || null;
  const shiftCtx = useMemo(
    () =>
      assistant
        ? resolveShiftContext(data, assistant.assistant_id)
        : { openRecord: null, targetShift: null, isCurrentShift: false },
    [data, assistant]
  );

  const assistantLabId = resolveAssistantLabId(
    data,
    assistant,
    shiftCtx,
    selectedLabId
  );

  const [machineLabId, setMachineLabId] = useState<string>(assistantLabId);

  useEffect(() => {
    setMachineLabId(assistantLabId);
  }, [assistantId, assistantLabId]);

  const prevSelectedLabIdRef = useRef<string | null>(selectedLabId);
  useEffect(() => {
    if (selectedLabId === prevSelectedLabIdRef.current) return;
    prevSelectedLabIdRef.current = selectedLabId;
    if (selectedLabId && labsById.has(selectedLabId)) {
      setMachineLabId(selectedLabId);
    }
  }, [selectedLabId, labsById]);

  const handleAttendance = async (action: AttendanceAction, shiftId: string) => {
    if (pendingAction) return;
    setPendingAction(true);
    try {
      const res = await apiClient.markAttendance({
        assistant_id: assistantId,
        shift_id: shiftId,
        action,
      });
      await onRefresh();
      if (action === "checkin") {
        onToast(
          t("asst.toast.checkedIn", {
            time: formatIsoTime(res.attendance?.check_in),
          }),
          { kind: "success" }
        );
      } else {
        const hrs = Number(res.attendance?.worked_hours || 0).toFixed(2);
        onToast(t("asst.toast.checkedOut", { hrs }), { kind: "success" });
      }
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("asst.toast.attendanceError"),
        { kind: "error" }
      );
    } finally {
      setPendingAction(false);
    }
  };

  const handleCheckinRes = async (reservationId: string) => {
    if (pendingAction) return;
    setPendingAction(true);
    try {
      await apiClient.checkinReservation({
        reservation_id: reservationId,
        actor_id: assistantId,
      });
      await onRefresh();
      onToast(t("asst.toast.arrivalConfirmed"), { kind: "success" });
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("asst.toast.arrivalError"),
        { kind: "error" }
      );
    } finally {
      setPendingAction(false);
    }
  };

  const handleCompleteRes = async (reservationId: string) => {
    if (pendingAction) return;
    setPendingAction(true);
    try {
      await apiClient.completeReservation({
        reservation_id: reservationId,
        actor_id: assistantId,
      });
      await onRefresh();
      onToast(t("student.toast.completed"), { kind: "success" });
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("student.toast.completeError"),
        { kind: "error" }
      );
    } finally {
      setPendingAction(false);
    }
  };

  const handleReleaseNoShows = async () => {
    if (pendingAction) return;
    setPendingAction(true);
    try {
      const res = await apiClient.releaseNoShows();
      await onRefresh();
      const count = Number(res.released_count || 0);
      onToast(
        count === 1
          ? t("asst.toast.releasedOne")
          : t("asst.toast.releasedMany", { count }),
        { kind: "success" }
      );
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("asst.toast.releaseError"),
        { kind: "error" }
      );
    } finally {
      setPendingAction(false);
    }
  };

  const handleToggleMachine = async (machineId: string) => {
    if (pendingAction || !assistantId) return;
    setPendingAction(true);
    try {
      const res = await apiClient.toggleMachineStatus({
        machine_id: machineId,
        actor_id: assistantId,
      });
      await onRefresh();
      const machine = res.machine;
      const code = machine?.code || machineId;
      const isOut = machine?.status === "OUT_OF_SERVICE";
      const message = isOut
        ? t("asst.toast.markedOos", { code })
        : t("asst.toast.returnedService", { code });

      onToast(message, {
        kind: isOut ? "warning" : "success",
        undoLabel: t("common.undo"),
        onUndo: async () => {
          await apiClient.toggleMachineStatus({
            machine_id: machineId,
            actor_id: assistantId,
          });
          await onRefresh();
          onToast(t("asst.toast.reverted", { code }), { kind: "info" });
        },
      });
    } catch (err) {
      onToast(
        err instanceof Error ? err.message : t("asst.toast.machineError"),
        { kind: "error" }
      );
    } finally {
      setPendingAction(false);
    }
  };

  // Shift Panel data
  const { openRecord, targetShift, isCurrentShift } = shiftCtx;
  const clockMinutes = toMinutes(data.clock_time);
  const targetStartMin = toMinutes(targetShift?.start_time);
  const targetEndMin = toMinutes(targetShift?.end_time);
  const canCheckInNow = Boolean(
    targetShift &&
      targetShift.day_date === data.clock_date &&
      clockMinutes !== null &&
      targetStartMin !== null &&
      targetEndMin !== null &&
      clockMinutes >= targetStartMin - 15 &&
      clockMinutes < targetEndMin
  );
  const upcomingShifts = (data.shifts || [])
    .filter(
      (s) =>
        s.assistant_id === assistantId &&
        s.status === "SCHEDULED" &&
        (s.day_date > data.clock_date ||
          (s.day_date === data.clock_date && s.end_time > data.clock_time))
    )
    .sort((a, b) =>
      `${a.day_date}T${a.start_time}`.localeCompare(
        `${b.day_date}T${b.start_time}`
      )
    )
    .slice(0, 8);
  const closedForTarget =
    targetShift && !openRecord
      ? (data.attendance_records || []).find(
          (r) => r.shift_id === targetShift.shift_id && r.is_closed
        )
      : null;

  // Today's reservations
  const studentsById = new Map(
    (data.students || []).map((s) => [s.student_id, s])
  );
  const machinesById = new Map(
    (data.machines || []).map((m) => [m.machine_id, m])
  );
  const todaysReservations = (data.reservations || []).filter(
    (r) =>
      r.lab_id === assistantLabId &&
      r.day_date === data.clock_date &&
      (r.status === "ACTIVE" || r.status === "CHECKED_IN")
  );
  const eligibleNoShows = todaysReservations.filter((r) => r.is_no_show_now).length;
  const assistantLab = labsById.get(assistantLabId);
  const assistantLabName = assistantLab
    ? getLabDisplayName(assistantLab.lab_id, lang, assistantLab.name)
    : assistantLabId || t("common.laboratory");

  // Machine Floorplan data
  const activeMachineLab =
    labsById.get(machineLabId) || (data.labs || [])[0] || null;
  const activeMachineLabId = activeMachineLab ? activeMachineLab.lab_id : "";
  const labMachines = (data.machines || []).filter(
    (m) => m.lab_id === activeMachineLabId
  );
  const occupiedMachineIds = new Set(
    (data.reservations || [])
      .filter(
        (r) =>
          r.lab_id === activeMachineLabId &&
          r.is_occupying &&
          r.day_date === data.clock_date &&
          r.start_time <= data.clock_time &&
          data.clock_time < r.end_time
      )
      .map((r) => r.machine_id)
  );
  const inServiceCount = labMachines.filter(
    (m) => m.status === "IN_SERVICE"
  ).length;
  const outOfServiceCount = labMachines.length - inServiceCount;

  // Attendance history
  const currentMonth = String(data.clock_date || "").slice(0, 7);
  const monthRecords = (data.attendance_records || [])
    .filter(
      (r) =>
        r.assistant_id === assistantId &&
        String(r.check_in || "").slice(0, 7) === currentMonth
    )
    .sort((a, b) => String(b.check_in).localeCompare(String(a.check_in)));

  const shiftLab = openRecord
    ? labsById.get(openRecord.lab_id)
    : targetShift
      ? labsById.get(targetShift.lab_id)
      : null;
  const shiftLabName = openRecord
    ? getLabDisplayName(openRecord.lab_id, lang, shiftLab?.name)
    : targetShift
      ? getLabDisplayName(targetShift.lab_id, lang, shiftLab?.name)
      : t("asst.noScheduledShifts");
  const shiftCampus = shiftLab
    ? getLabCampusLabel(shiftLab.lab_id, lang, shiftLab.campus)
    : "";
  const showSurcharge = Boolean(
    openRecord?.qualifies_for_surcharge ||
      (!openRecord && targetShift?.qualifies_for_surcharge)
  );

  const shiftStatusClass = openRecord
    ? "is-open"
    : targetShift && isCurrentShift
      ? "is-info"
      : "is-muted";
  const shiftStatusLabel = openRecord
    ? t("asst.status.inShift")
    : targetShift && isCurrentShift
      ? t("asst.status.activeShift")
      : targetShift
        ? t("asst.status.nextShift")
        : t("asst.status.noShift");

  const ctaButtonStyle = {
    width: "auto",
    height: "40px",
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    gap: "0.45rem",
    whiteSpace: "nowrap" as const,
  };

  const tabs: { id: AssistantTab; label: string; icon: ReactNode }[] = [
    {
      id: "ops",
      label: t("asst.shiftAttendance"),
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
          <polyline points="12 7 12 12 15.5 14" />
        </svg>
      ),
    },
    {
      id: "stations",
      label: t("asst.machineStatus"),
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
          <rect x="3" y="4" width="7" height="7" rx="1.5" />
          <rect x="14" y="4" width="7" height="7" rx="1.5" />
          <rect x="3" y="14" width="7" height="7" rx="1.5" />
          <rect x="14" y="14" width="7" height="7" rx="1.5" />
        </svg>
      ),
    },
    {
      id: "history",
      label: t("asst.historyTitle"),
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
          <rect x="3" y="4" width="18" height="17" rx="2" />
          <path d="M8 2v4M16 2v4M3 10h18" />
        </svg>
      ),
    },
  ];

  const renderStationTile = (m: MachineDTO, monitor: MonitorEdge) => {
    const isOos = m.status === "OUT_OF_SERVICE";
    const isBusy = !isOos && occupiedMachineIds.has(m.machine_id);
    const benchCode = m.code.match(/(\d+)$/)?.[1]?.padStart(2, "0") ?? m.code;
    const shortCode = formatMachineCode(m.code);
    const stateLabel = isOos
      ? t("asst.state.oos")
      : isBusy
        ? t("asst.state.busy")
        : t("asst.state.inService");
    const actionHint = isOos
      ? t("asst.hint.returnService")
      : t("asst.hint.reportOos");

    return (
      <button
        key={m.machine_id}
        type="button"
        className={`bench-tile ${isOos ? "is-oos" : isBusy ? "is-in-use" : ""}`}
        disabled={pendingAction}
        aria-pressed={isOos}
        aria-label={`${m.code}, ${stateLabel}, ${actionHint}`}
        title={`${shortCode} · ${stateLabel}`}
        onClick={() => void handleToggleMachine(m.machine_id)}
      >
        <span
          className={`bench-monitor-bar is-${monitor}`}
          aria-hidden="true"
        />
        <span className="bench-top-row">
          <span className="bench-id">{benchCode}</span>
          {isOos ? (
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          ) : (
            <span className="bench-status-dot" aria-hidden="true" />
          )}
        </span>
      </button>
    );
  };

  return (
    <div className="fluent-shell">
      <div className="split-workspace">
        <section className="workspace-left">
          <div className="inline-stepper-bar">
            <ol
              className="stepper stepper-icons"
              aria-label={t("asst.title")}
            >
              {tabs.map((tab) => {
                const active = tab.id === activeTab;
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

          {activeTab === "ops" && (
            <div className="ops-workspace">
              {/* Header */}
              <header className="ops-header">
                <h1 className="apple-heading" style={{ margin: 0 }}>
                  <span className="apple-heading-strong">{t("asst.title")}</span>{" "}
                  <span className="apple-heading-muted">
                    {assistant
                      ? t("asst.subtitleNamed", { name: assistant.full_name })
                      : t("asst.subtitleFallback")}
                  </span>
                </h1>

                <div className="ops-header-meta">
                  {assistant && (
                    <>
                      <span>
                        {t("asst.weekLoad", {
                          cat: assistant.category,
                          used: assistant.assigned_hours_current_week,
                          cap: assistant.weekly_hours_cap,
                        })}
                      </span>
                      <span className="ops-header-sep" aria-hidden="true" />
                    </>
                  )}
                  <span className={`ops-status ${shiftStatusClass}`}>
                    <span className="ops-status-sq" aria-hidden="true" />
                    <span>{shiftStatusLabel}</span>
                  </span>
                </div>
              </header>

              {/* Top Focus Shift Card */}
              <section
                className={`ops-shift-bar ${
                  openRecord ? "is-live" : targetShift ? "is-ready" : ""
                }`}
                aria-label={t("asst.shiftAttendance")}
              >
                <div className="ops-shift-main">
                  {(openRecord || targetShift) && (
                    <span
                      className={`apple-eyebrow ${openRecord ? "is-green" : ""}`}
                    >
                      {shiftStatusLabel}
                    </span>
                  )}
                  <div className="ops-shift-top">
                    <span className="ops-shift-title">{shiftLabName}</span>
                    {showSurcharge && (
                      <span className="ops-tag is-accent">
                        {t("common.surchargeShort")}
                      </span>
                    )}
                  </div>

                  {(openRecord || targetShift) && (
                    <div className="ops-shift-meta">
                      {openRecord ? (
                        <>
                          {shiftCampus && (
                            <>
                              <span>{shiftCampus}</span>
                              <span aria-hidden="true">·</span>
                            </>
                          )}
                          <span>
                            {targetShift
                              ? `${getShortWeekdayFromIso(
                                  targetShift.day_date,
                                  lang,
                                  targetShift.weekday_label
                                )} ${targetShift.day_date} · ${targetShift.start_time} – ${
                                  targetShift.end_time
                                }`
                              : t("asst.shiftLabel", { id: openRecord.shift_id })}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span>
                            {t("asst.checkInRecorded")}:{" "}
                            {formatIsoTimestamp(openRecord.check_in)}
                          </span>
                        </>
                      ) : targetShift ? (
                        <>
                          {shiftCampus && (
                            <>
                              <span>{shiftCampus}</span>
                              <span aria-hidden="true">·</span>
                            </>
                          )}
                          <span>
                            {targetShift.day_date === data.clock_date
                              ? t("common.today")
                              : `${getShortWeekdayFromIso(
                                  targetShift.day_date,
                                  lang,
                                  targetShift.weekday_label
                                )} ${targetShift.day_date}`}{" "}
                            · {targetShift.start_time} – {targetShift.end_time}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span>
                            {closedForTarget
                              ? t("asst.prevCheckout", {
                                  hrs: Number(closedForTarget.worked_hours).toFixed(2),
                                })
                              : t("asst.noCheckin")}
                          </span>
                        </>
                      ) : null}
                    </div>
                  )}
                </div>

                <div className="ops-shift-actions">
                  {openRecord ? (
                    <button
                      type="button"
                      id="btn-attendance-cta"
                      className="btn-cta-primary"
                      style={ctaButtonStyle}
                      disabled={pendingAction}
                      onClick={() =>
                        void handleAttendance("checkout", openRecord.shift_id)
                      }
                    >
                      <svg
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
                        <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                        <polyline points="16 17 21 12 16 7" />
                        <line x1="21" y1="12" x2="9" y2="12" />
                      </svg>
                      <span>{t("asst.clockOut")}</span>
                    </button>
                  ) : targetShift ? (
                    <button
                      type="button"
                      id="btn-attendance-cta"
                      className={
                        assistant?.status === "ACTIVE" && canCheckInNow
                          ? "btn-cta-primary"
                          : "btn-cta-secondary"
                      }
                      style={ctaButtonStyle}
                      disabled={
                        pendingAction ||
                        assistant?.status !== "ACTIVE" ||
                        !canCheckInNow
                      }
                      title={
                        !canCheckInNow
                          ? lang === "es"
                            ? "Disponible al iniciar el turno (15 min antes)"
                            : "Available when shift starts (15 min prior)"
                          : undefined
                      }
                      onClick={() =>
                        void handleAttendance("checkin", targetShift.shift_id)
                      }
                    >
                      <svg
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
                        <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4" />
                        <polyline points="10 17 15 12 10 7" />
                        <line x1="15" y1="12" x2="3" y2="12" />
                      </svg>
                      <span>{t("asst.clockInShift")}</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      id="btn-attendance-cta"
                      className="btn-cta-secondary"
                      style={ctaButtonStyle}
                      disabled
                    >
                      <span>{t("asst.clockInShift")}</span>
                    </button>
                  )}
                </div>
              </section>

              {upcomingShifts.length > 0 && (
                <section
                  className="ops-section"
                  aria-label={
                    lang === "es"
                      ? "Turnos programados"
                      : "Scheduled shifts"
                  }
                >
                  <div className="ops-section-head">
                    <div className="ops-section-title-group">
                      <h2 className="ops-section-title">
                        {lang === "es"
                          ? "Turnos programados"
                          : "Scheduled shifts"}
                      </h2>
                      <p className="ops-section-desc">
                        {lang === "es"
                          ? "Próximos turnos asignados"
                          : "Upcoming assigned shifts"}
                      </p>
                    </div>
                    <span
                      className="muted"
                      style={{
                        fontSize: "12.5px",
                        fontWeight: 600,
                        fontVariantNumeric: "tabular-nums",
                      }}
                    >
                      {upcomingShifts.length}
                    </span>
                  </div>
                  <div className="ops-table-wrap">
                    <table className="ops-table">
                      <thead>
                        <tr>
                          <th>{t("asst.table.date")}</th>
                          <th>{t("asst.table.lab")}</th>
                          <th>{t("asst.shiftSchedule")}</th>
                          <th>{t("asst.table.hours")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {upcomingShifts.map((s) => {
                          const sLab = labsById.get(s.lab_id);
                          return (
                            <tr key={s.shift_id}>
                              <td style={{ fontVariantNumeric: "tabular-nums" }}>
                                {getShortWeekdayFromIso(
                                  s.day_date,
                                  lang,
                                  s.weekday_label
                                )}{" "}
                                {s.day_date}
                              </td>
                              <td>
                                {getLabDisplayName(s.lab_id, lang, sLab?.name)}
                              </td>
                              <td style={{ fontVariantNumeric: "tabular-nums" }}>
                                {s.start_time} – {s.end_time}
                              </td>
                              <td style={{ fontVariantNumeric: "tabular-nums" }}>
                                {Number(s.duration_hours).toFixed(1)} h
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              {/* Today's Reservations (Borderless on Canvas) */}
              <section
                className="ops-section"
                aria-label={t("asst.shiftAndResAria")}
              >
                <div className="ops-section-head">
                  <div className="ops-section-title-group">
                    <h2 className="ops-section-title">
                      {t("asst.todaysReservations")}
                    </h2>
                    <p className="ops-section-desc">{assistantLabName}</p>
                  </div>
                  <span
                    className="muted"
                    style={{
                      fontSize: "12.5px",
                      fontWeight: 600,
                      fontVariantNumeric: "tabular-nums",
                    }}
                  >
                    {todaysReservations.length}
                  </span>
                </div>

                {!todaysReservations.length ? (
                  <div className="ops-empty">
                    {t("asst.noActiveReservations", { lab: assistantLabName })}
                  </div>
                ) : (
                  <div className="ops-list">
                    {todaysReservations.map((r) => {
                      const student = studentsById.get(r.student_id);
                      const machine = machinesById.get(r.machine_id);
                      const studentLabel = student
                        ? student.full_name
                        : r.student_id;
                      const machineCode = formatMachineCode(
                        machine ? machine.code : r.machine_id
                      );

                      return (
                        <div key={r.reservation_id} className="ops-list-row">
                          <div className="ops-list-main">
                            <div className="ops-list-primary">
                              <span className="ops-code">{machineCode}</span>
                              <span className="ops-time">
                                {r.start_time} – {r.end_time}
                              </span>
                              {r.status === "CHECKED_IN" ? (
                                <span className="ops-status is-open">
                                  <span
                                    className="ops-status-sq"
                                    aria-hidden="true"
                                  />
                                  <span>{t("asst.res.inUse")}</span>
                                </span>
                              ) : r.is_no_show_now ? (
                                <span className="ops-status is-danger">
                                  <span
                                    className="ops-status-sq"
                                    aria-hidden="true"
                                  />
                                  <span>{t("asst.res.noShow")}</span>
                                </span>
                              ) : (
                                <span className="ops-status is-warn">
                                  <span
                                    className="ops-status-sq"
                                    aria-hidden="true"
                                  />
                                  <span>{t("asst.res.reserved")}</span>
                                </span>
                              )}
                            </div>
                            <div className="ops-list-secondary">
                              <strong>{studentLabel}</strong>
                              <span
                                style={{ fontVariantNumeric: "tabular-nums" }}
                              >
                                {r.student_id}
                              </span>
                            </div>
                          </div>

                          <div className="ops-list-actions">
                            {r.status === "CHECKED_IN" ? (
                              <button
                                type="button"
                                className="ops-btn"
                                disabled={pendingAction}
                                onClick={() =>
                                  void handleCompleteRes(r.reservation_id)
                                }
                              >
                                <span>{t("student.endSession")}</span>
                              </button>
                            ) : r.is_no_show_now ? (
                              <span className="ops-status is-danger">
                                {t("asst.res.exceededGrace")}
                              </span>
                            ) : (
                              <button
                                type="button"
                                className="ops-btn ops-btn-primary"
                                disabled={pendingAction}
                                onClick={() =>
                                  void handleCheckinRes(r.reservation_id)
                                }
                              >
                                <svg
                                  width="14"
                                  height="14"
                                  viewBox="0 0 24 24"
                                  fill="none"
                                  stroke="currentColor"
                                  strokeWidth="2.4"
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                  aria-hidden="true"
                                >
                                  <polyline points="20 6 9 17 4 12" />
                                </svg>
                                <span>{t("asst.res.confirmArrival")}</span>
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {eligibleNoShows > 0 && (
                  <div className="ops-section-footer">
                    <span className="ops-status is-danger">
                      <span className="ops-status-sq" aria-hidden="true" />
                      <span style={{ fontVariantNumeric: "tabular-nums" }}>
                        {eligibleNoShows === 1
                          ? t("asst.expiredOne")
                          : t("asst.expiredMany", { count: eligibleNoShows })}
                      </span>
                    </span>
                    <button
                      type="button"
                      id="btn-release-noshows"
                      className="ops-btn ops-btn-danger"
                      disabled={pendingAction}
                      onClick={() => void handleReleaseNoShows()}
                    >
                      {t("asst.releaseNoShows")}
                    </button>
                  </div>
                )}
              </section>
            </div>
          )}

          {activeTab === "stations" && (
            <div className="floorplan-card">
              <div className="floorplan-card-head">
                <div className="apple-heading apple-heading-sm">
                  <span className="apple-heading-strong">
                    {t("asst.machineStatus")}
                  </span>{" "}
                  <span className="apple-heading-muted">
                    {t("asst.machineDesc")}
                  </span>
                </div>
                <div
                  className="multi-cue-legend"
                  aria-label={t("asst.legendAria")}
                >
                  <div className="legend-item">
                    <span
                      className="legend-box is-available"
                      aria-hidden="true"
                    >
                      <span className="legend-dot" />
                    </span>
                    <span>{t("asst.legend.inService")}</span>
                  </div>
                  <div className="legend-item">
                    <span
                      className="ops-legend-box is-in-use"
                      aria-hidden="true"
                    >
                      <span
                        className="legend-dot"
                        style={{ background: "currentColor" }}
                      />
                    </span>
                    <span>{t("asst.legend.inUse")}</span>
                  </div>
                  <div className="legend-item">
                    <span className="ops-legend-box is-oos" aria-hidden="true">
                      <svg
                        width="11"
                        height="11"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.8"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <line x1="18" y1="6" x2="6" y2="18" />
                        <line x1="6" y1="6" x2="18" y2="18" />
                      </svg>
                    </span>
                    <span>{t("asst.legend.maintenance")}</span>
                  </div>
                </div>
              </div>

              <div className="ops-floorplan-toolbar">
                <div className="ops-floorplan-select-wrap">
                  <label htmlFor="machine-lab-select" className="sr-only">
                    {t("common.laboratory")}
                  </label>
                  <select
                    id="machine-lab-select"
                    className="ops-select"
                    value={activeMachineLabId}
                    onChange={(e) => setMachineLabId(e.target.value)}
                  >
                    {(data.labs || []).map((l) => (
                      <option key={l.lab_id} value={l.lab_id}>
                        {getLabDisplayName(l.lab_id, lang, l.name)} (
                        {l.in_service_count}/{l.total_machines})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="ops-header-meta">
                  <span className="ops-status is-open">
                    <span className="ops-status-sq" aria-hidden="true" />
                    <span>
                      {t("asst.inServiceCount", { count: inServiceCount })}
                    </span>
                  </span>
                  <span
                    className={`ops-status ${
                      outOfServiceCount > 0 ? "is-danger" : "is-muted"
                    }`}
                  >
                    <span className="ops-status-sq" aria-hidden="true" />
                    <span>
                      {t("asst.oosCount", { count: outOfServiceCount })}
                    </span>
                  </span>
                </div>
              </div>

              <LabFloorplan
                labId={activeMachineLabId}
                machines={labMachines}
                emptyMessage={t("asst.noStations")}
                renderTile={renderStationTile}
              />
            </div>
          )}

          {activeTab === "history" && (
            <div className="ops-workspace">
              <section
                id="assistant-history-disclosure"
                className="ops-section"
                aria-label={t("asst.historyTitle")}
              >
                <div className="ops-section-head">
                  <div className="ops-section-title-group">
                    <h2 className="ops-section-title">
                      {t("asst.historyTitle")}
                    </h2>
                    <p
                      className="ops-section-desc"
                      style={{ fontVariantNumeric: "tabular-nums" }}
                    >
                      {assistant
                        ? `${assistant.full_name} · ${currentMonth}`
                        : currentMonth}
                    </p>
                  </div>
                  <span
                    className="muted"
                    style={{
                      fontSize: "12.5px",
                      fontWeight: 600,
                      fontVariantNumeric: "tabular-nums",
                    }}
                  >
                    {monthRecords.length}
                  </span>
                </div>

                {!monthRecords.length ? (
                  <div className="ops-empty">{t("asst.historyEmpty")}</div>
                ) : (
                  <div className="ops-table-wrap">
                    <table className="ops-table">
                      <thead>
                        <tr>
                          <th>{t("asst.table.date")}</th>
                          <th>{t("asst.table.lab")}</th>
                          <th>{t("asst.table.in")}</th>
                          <th>{t("asst.table.out")}</th>
                          <th>{t("asst.table.hours")}</th>
                          <th>{t("asst.table.status")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {monthRecords.map((r) => {
                          const lab = labsById.get(r.lab_id);
                          const labName = getLabDisplayName(
                            r.lab_id,
                            lang,
                            lab?.name
                          );
                          return (
                            <tr key={r.record_id}>
                              <td
                                style={{ fontVariantNumeric: "tabular-nums" }}
                              >
                                {formatIsoDate(r.check_in)}
                              </td>
                              <td>{labName}</td>
                              <td
                                style={{ fontVariantNumeric: "tabular-nums" }}
                              >
                                {formatIsoTime(r.check_in)}
                              </td>
                              <td
                                style={{ fontVariantNumeric: "tabular-nums" }}
                              >
                                {r.is_closed
                                  ? formatIsoTime(r.check_out)
                                  : t("asst.table.ongoing")}
                              </td>
                              <td
                                style={{ fontVariantNumeric: "tabular-nums" }}
                              >
                                {r.is_closed
                                  ? `${Number(r.worked_hours).toFixed(2)} h`
                                  : "—"}
                                {r.qualifies_for_surcharge && (
                                  <>
                                    {" "}
                                    <span className="ops-tag is-accent">
                                      +25%
                                    </span>
                                  </>
                                )}
                              </td>
                              <td>
                                {r.is_closed ? (
                                  <span className="ops-status is-muted">
                                    <span
                                      className="ops-status-sq"
                                      aria-hidden="true"
                                    />
                                    <span>{t("asst.table.closed")}</span>
                                  </span>
                                ) : (
                                  <span className="ops-status is-open">
                                    <span
                                      className="ops-status-sq"
                                      aria-hidden="true"
                                    />
                                    <span>{t("asst.table.open")}</span>
                                  </span>
                                )}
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
        </section>
      </div>
    </div>
  );
}
