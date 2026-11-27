import { useEffect, useId, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { Icon } from "../components/Icon";
import { FloorplanLegend, LabFloorplan, StationTile, type StationState } from "../components/LabFloorplan";
import type { ShowToast } from "../components/ToastRegion";
import {
  Badge,
  Callout,
  Checklist,
  EmptyState,
  KeyValue,
  Meter,
  PageHeader,
  RuleStrip,
  Section,
  TabPanel,
  Tabs,
  type CheckItem,
  type Tone,
} from "../components/ui";
import { useLanguage } from "../i18n/LanguageContext";
import type { TranslationKey } from "../i18n/translations";
import type { ReservationDTO, ReservationStatus, StateSnapshotResponse } from "../types/api";
import { describeError, errorLine, type FriendlyError } from "../utils/errors";
import {
  cleanName,
  formatDateLong,
  formatDateShort,
  formatDayOfMonth,
  formatDuration,
  formatHours,
  formatTimeRange,
  formatWeekdayShort,
  stationNumber,
} from "../utils/format";
import {
  DAY_END_MINUTES,
  DAY_START_MINUTES,
  NO_SHOW_GRACE_MINUTES,
  RESERVATION_MAX_MINUTES,
  RESERVATION_WEEKLY_HOURS,
  getNow,
  labName,
  machineBusy,
  minutesUntilRelease,
  nextOpening,
  occupyingReservation,
  scheduledShiftsFor,
  studentHoursInWeek,
  studentReservations,
} from "../utils/rules";
import { addDays, compareDateTime, fromMinutes, isoWeekOf, toMinutes } from "../utils/time";

interface ViewProps {
  data: StateSnapshotResponse;
  personaId: string;
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
}

const DURATIONS = [30, 60, 90, 120];
const STEP = 30;
const DAYS_AHEAD = 7;

export const RES_STATUS: Record<ReservationStatus, { key: TranslationKey; tone: Tone }> = {
  ACTIVE: { key: "res.status.ACTIVE", tone: "accent" },
  CHECKED_IN: { key: "res.status.CHECKED_IN", tone: "success" },
  COMPLETED: { key: "res.status.COMPLETED", tone: "neutral" },
  CANCELLED_BY_STUDENT: { key: "res.status.CANCELLED_BY_STUDENT", tone: "neutral" },
  CANCELLED_BY_SYSTEM: { key: "res.status.CANCELLED_BY_SYSTEM", tone: "warning" },
  RELEASED_NO_SHOW: { key: "res.status.RELEASED_NO_SHOW", tone: "danger" },
};

interface StartOption {
  value: string;
  shiftEnd: number;
  shiftId: string;
}

function startOptionsFor(data: StateSnapshotResponse, labId: string, date: string): StartOption[] {
  const now = getNow(data);
  const out: StartOption[] = [];
  for (const shift of scheduledShiftsFor(data, labId, date)) {
    const sStart = toMinutes(shift.start_time);
    const sEnd = toMinutes(shift.end_time);
    let first = sStart;
    if (date === now.date) first = Math.max(first, Math.ceil(now.minutes / STEP) * STEP);
    if (date < now.date) continue;
    for (let m = first; m + STEP <= sEnd; m += STEP) {
      if (!out.some((o) => o.value === fromMinutes(m))) out.push({ value: fromMinutes(m), shiftEnd: sEnd, shiftId: shift.shift_id });
    }
  }
  return out.sort((a, b) => a.value.localeCompare(b.value));
}

export function StudentView({ data, personaId, onRefresh, onToast }: ViewProps) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const student = data.students.find((s) => s.student_id === personaId);
  const occupying = occupyingReservation(data, personaId);
  const [tab, setTab] = useState<"book" | "mine">("book");

  const [labId, setLabId] = useState<string>(
    () => data.labs.find((l) => l.is_open_now)?.lab_id ?? data.labs[0]?.lab_id ?? ""
  );
  const [date, setDate] = useState<string>(now.date);
  const [start, setStart] = useState<string>("");
  const [duration, setDuration] = useState<number>(60);
  const [machineId, setMachineId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [error, setError] = useState<FriendlyError | null>(null);
  const startId = useId();

  const lab = data.labs.find((l) => l.lab_id === labId) ?? data.labs[0];
  const dates = useMemo(() => Array.from({ length: DAYS_AHEAD }, (_, i) => addDays(now.date, i)), [now.date]);
  const options = useMemo(() => startOptionsFor(data, labId, date), [data, labId, date]);
  const selectedOption = options.find((o) => o.value === start);

  // Keep the selection valid when lab, date or the clock change.
  useEffect(() => {
    if (!options.length) {
      if (start) setStart("");
      return;
    }
    if (!selectedOption) setStart(options[0].value);
  }, [options, selectedOption, start]);

  const week = isoWeekOf(date);
  const usedThisWeek = studentHoursInWeek(data, personaId, week);
  const remainingMinutes = Math.max(0, (RESERVATION_WEEKLY_HOURS - usedThisWeek) * 60);
  const startMin = toMinutes(start);
  const untilClose = selectedOption ? selectedOption.shiftEnd - startMin : 0;
  const maxDuration = Math.min(RESERVATION_MAX_MINUTES, untilClose, remainingMinutes);

  useEffect(() => {
    if (selectedOption && duration > maxDuration) {
      const fit = [...DURATIONS].reverse().find((d) => d <= maxDuration);
      if (fit) setDuration(fit);
    }
  }, [selectedOption, duration, maxDuration]);

  const endMin = startMin + duration;
  const end = start ? fromMinutes(endMin) : "";
  const shiftForSlot = selectedOption
    ? data.shifts.find((s) => s.shift_id === selectedOption.shiftId)
    : undefined;
  const machines = data.machines.filter((m) => m.lab_id === lab?.lab_id);

  const stationState = (machineIdToCheck: string, status: string): StationState => {
    if (status === "OUT_OF_SERVICE") return "oos";
    if (start) {
      const busy = machineBusy(data, machineIdToCheck, date, startMin, endMin);
      if (busy) return busy.student_id === personaId ? "mine" : "busy";
    }
    return machineIdToCheck === machineId ? "selected" : "available";
  };

  const freeCount = start
    ? machines.filter((m) => {
        const s = stationState(m.machine_id, m.status);
        return s === "available" || s === "selected";
      }).length
    : 0;

  // Drop a selection that became unavailable for the new slot.
  useEffect(() => {
    if (!machineId) return;
    const m = data.machines.find((x) => x.machine_id === machineId);
    if (!m || m.lab_id !== labId) {
      setMachineId(null);
      return;
    }
    const busy = start ? machineBusy(data, machineId, date, startMin, endMin) : undefined;
    if (m.status !== "IN_SERVICE" || busy) setMachineId(null);
  }, [data, machineId, labId, date, start, startMin, endMin]);

  useEffect(() => setError(null), [labId, date, start, duration, machineId]);

  const selectedMachine = machines.find((m) => m.machine_id === machineId);
  const inactive = student && !student.active;
  const weeklyOk = usedThisWeek * 60 + duration <= RESERVATION_WEEKLY_HOURS * 60;

  const checks: CheckItem[] = [
    {
      id: "open",
      state: shiftForSlot ? "ok" : "fail",
      label: shiftForSlot ? t("student.check.open") : t("student.check.closed"),
      detail: shiftForSlot
        ? t("student.check.openDetail", {
            name: cleanName(data.assistants.find((a) => a.assistant_id === shiftForSlot.assistant_id)?.full_name),
            range: formatTimeRange(shiftForSlot.start_time, shiftForSlot.end_time),
          })
        : undefined,
    },
    {
      id: "duration",
      state: duration <= RESERVATION_MAX_MINUTES ? "ok" : "fail",
      label: t("student.check.duration", { duration: formatDuration(duration) }),
    },
    {
      id: "active",
      state: occupying ? "fail" : "ok",
      label: occupying ? t("student.check.hasActive") : t("student.check.noActive"),
    },
    {
      id: "weekly",
      state: weeklyOk ? "ok" : "fail",
      label: t("student.check.weekly", {
        after: formatHours(usedThisWeek + duration / 60, lang),
        max: RESERVATION_WEEKLY_HOURS,
      }),
    },
    {
      id: "station",
      state: selectedMachine ? "ok" : "pending",
      label: selectedMachine
        ? t("student.check.station", { n: stationNumber(selectedMachine.code) })
        : t("student.check.pickStation"),
    },
  ];
  const canSubmit = !!lab && !!start && !!selectedMachine && !!shiftForSlot && !occupying && weeklyOk && !inactive;

  const submit = async () => {
    if (!lab || !selectedMachine || !canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.reserveMachine({
        student_id: personaId,
        lab_id: lab.lab_id,
        machine_id: selectedMachine.machine_id,
        day_date: date,
        start_time: start,
        end_time: end,
      });
      await onRefresh();
      setMachineId(null);
      onToast(t("student.toast.booked"), {
        kind: "success",
        detail: `${lab.name} · ${t("common.station")} ${stationNumber(selectedMachine.code)} · ${formatDateShort(date, lang)} ${formatTimeRange(start, end)}`,
      });
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(describeError(err, t, "reservation"));
      await onRefresh().catch(() => undefined);
    } finally {
      setSubmitting(false);
    }
  };

  const runAction = async (r: ReservationDTO, kind: "checkin" | "cancel" | "complete") => {
    setActionBusy(`${kind}-${r.reservation_id}`);
    try {
      if (kind === "checkin") {
        await apiClient.checkinReservation({ reservation_id: r.reservation_id });
        await onRefresh();
        onToast(t("student.toast.checkedIn"), { kind: "success" });
      } else if (kind === "complete") {
        await apiClient.completeReservation({ reservation_id: r.reservation_id });
        await onRefresh();
        onToast(t("student.toast.completed"), { kind: "success" });
      } else {
        await apiClient.cancelReservation({ reservation_id: r.reservation_id });
        await onRefresh();
        onToast(t("student.toast.cancelled"), {
          kind: "info",
          detail: t("student.toast.cancelledDetail"),
          onUndo: async () => {
            // Undo = book the same slot again (only possible if still valid).
            try {
              await apiClient.reserveMachine({
                student_id: r.student_id,
                lab_id: r.lab_id,
                machine_id: r.machine_id,
                day_date: r.day_date,
                start_time: r.start_time,
                end_time: r.end_time,
              });
              await onRefresh();
              onToast(t("student.toast.restored"), { kind: "success" });
            } catch (err) {
              onToast(errorLine(err, t, "reservation"), { kind: "error" });
            }
          },
        });
      }
    } catch (err) {
      const e = describeError(err, t, "reservation");
      onToast(e.title, { kind: "error", detail: e.hint });
      await onRefresh().catch(() => undefined);
    } finally {
      setActionBusy(null);
    }
  };

  const mine = studentReservations(data, personaId).sort((a, b) =>
    compareDateTime(b.day_date, toMinutes(b.start_time), a.day_date, toMinutes(a.start_time))
  );
  const nextOpen = lab ? nextOpening(data, lab.lab_id) : undefined;
  const nextDateWithShifts = lab
    ? dates.find((d) => d > date && startOptionsFor(data, lab.lab_id, d).length > 0)
    : undefined;

  return (
    <>
      <PageHeader
        title={t("student.title")}
        subtitle={t("student.subtitle")}
        aside={
          <div className="header-meter">
            <div className="header-meter-text">
              <span className="muted small">{t("student.weekUsage")}</span>
              <strong className="tabular">
                {t("common.ofHours", {
                  used: formatHours(studentHoursInWeek(data, personaId, now.week), lang),
                  max: RESERVATION_WEEKLY_HOURS,
                })}
              </strong>
            </div>
            <Meter
              value={studentHoursInWeek(data, personaId, now.week)}
              max={RESERVATION_WEEKLY_HOURS}
              label={t("student.weekUsage")}
              valueText={t("common.ofHours", {
                used: formatHours(studentHoursInWeek(data, personaId, now.week), lang),
                max: RESERVATION_WEEKLY_HOURS,
              })}
            />
          </div>
        }
      />

      <RuleStrip
        label={t("student.rulesLabel")}
        rules={[
          { icon: "clock", text: t("student.rule.max", { h: RESERVATION_MAX_MINUTES / 60 }) },
          { icon: "lock", text: t("student.rule.oneActive") },
          { icon: "calendar", text: t("student.rule.weekly", { h: RESERVATION_WEEKLY_HOURS }) },
          { icon: "alert", text: t("student.rule.noShow", { min: NO_SHOW_GRACE_MINUTES }) },
          { icon: "users", text: t("student.rule.openOnly") },
        ]}
      />

      {inactive && (
        <Callout tone="danger" title={t("student.inactiveTitle")}>
          {t("student.inactiveBody")}
        </Callout>
      )}

      {occupying && (
        <ActiveReservation
          r={occupying}
          data={data}
          busy={actionBusy}
          onAction={(kind) => void runAction(occupying, kind)}
        />
      )}

      <Tabs
        idPrefix="student"
        label={t("student.tabsLabel")}
        value={tab}
        onChange={setTab}
        items={[
          { id: "book", label: t("student.tab.book"), icon: "plus" },
          { id: "mine", label: t("student.tab.mine"), icon: "history", count: mine.length },
        ]}
      />

      {tab === "book" && (
        <TabPanel idPrefix="student" id="book">
          {occupying ? (
            <Callout tone="info" title={t("student.blockedTitle")}>
              {t("student.blockedBody")}
            </Callout>
          ) : (
            <div className="booking">
              <div className="booking-main">
                <Section step={1} title={t("student.step.lab")} description={t("student.step.labDesc")}>
                  <div className="choice-grid" role="radiogroup" aria-label={t("student.step.lab")}>
                    {data.labs.map((l) => {
                      const opening = nextOpening(data, l.lab_id);
                      return (
                        <label key={l.lab_id} className={`choice ${l.lab_id === labId ? "is-checked" : ""}`}>
                          <input
                            type="radio"
                            name="lab"
                            className="sr-only"
                            checked={l.lab_id === labId}
                            onChange={() => {
                              setLabId(l.lab_id);
                              setMachineId(null);
                            }}
                          />
                          <span className="choice-top">
                            <span className="choice-title">{l.name}</span>
                            {l.is_open_now ? (
                              <Badge tone="success" icon="check">
                                {t("lab.openNow")}
                              </Badge>
                            ) : (
                              <Badge tone="neutral" icon="lock">
                                {t("lab.closedNow")}
                              </Badge>
                            )}
                          </span>
                          <span className="choice-sub">{l.campus}</span>
                          <span className="choice-meta">
                            <span>
                              <Icon name="monitor" size={14} /> {t("lab.inService", { n: l.in_service_count, total: l.total_machines })}
                            </span>
                            {!l.is_open_now && opening && (
                              <span>
                                {t("lab.opensAt", {
                                  when:
                                    opening.day_date === now.date
                                      ? opening.start_time
                                      : `${formatDateShort(opening.day_date, lang)} ${opening.start_time}`,
                                })}
                              </span>
                            )}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </Section>

                <Section step={2} title={t("student.step.time")} description={t("student.step.timeDesc")}>
                  <fieldset className="fieldset">
                    <legend className="label">{t("student.date")}</legend>
                    <div className="date-strip">
                      {dates.map((d) => {
                        const hasShifts = lab ? scheduledShiftsFor(data, lab.lab_id, d).length > 0 : false;
                        return (
                          <label
                            key={d}
                            className={`date-chip ${d === date ? "is-checked" : ""} ${hasShifts ? "" : "is-closed"}`}
                            title={hasShifts ? undefined : t("student.dayClosed")}
                          >
                            <input
                              type="radio"
                              name="date"
                              className="sr-only"
                              checked={d === date}
                              onChange={() => setDate(d)}
                              aria-label={`${formatDateLong(d, lang)}${hasShifts ? "" : ` · ${t("student.dayClosed")}`}`}
                            />
                            <span className="date-chip-wd" aria-hidden="true">
                              {d === now.date ? t("common.today") : formatWeekdayShort(d, lang)}
                            </span>
                            <span className="date-chip-day" aria-hidden="true">
                              {formatDayOfMonth(d)}
                            </span>
                            <span className="date-chip-dot" aria-hidden="true" />
                          </label>
                        );
                      })}
                    </div>
                  </fieldset>

                  <DayTimeline
                    data={data}
                    labId={labId}
                    date={date}
                    start={start ? startMin : null}
                    end={start ? endMin : null}
                    onPick={(m) => {
                      const v = fromMinutes(m);
                      if (options.some((o) => o.value === v)) setStart(v);
                    }}
                  />

                  {options.length === 0 ? (
                    <EmptyState
                      icon="lock"
                      title={date === now.date ? t("student.noSlotsToday") : t("student.noSlotsDay")}
                      action={
                        nextDateWithShifts ? (
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDate(nextDateWithShifts)}>
                            {t("student.goToDate", { date: formatDateShort(nextDateWithShifts, lang) })}
                          </button>
                        ) : undefined
                      }
                    >
                      {nextOpen
                        ? t("student.nextOpening", {
                            when: `${formatDateShort(nextOpen.day_date, lang)} ${nextOpen.start_time}`,
                          })
                        : t("student.noUpcoming")}
                    </EmptyState>
                  ) : (
                    <div className="time-row">
                      <div className="field">
                        <label htmlFor={startId} className="label">
                          {t("student.start")}
                        </label>
                        <select id={startId} className="input" value={start} onChange={(e) => setStart(e.target.value)}>
                          {options.map((o) => (
                            <option key={o.value} value={o.value}>
                              {o.value}
                            </option>
                          ))}
                        </select>
                      </div>
                      <fieldset className="fieldset field">
                        <legend className="label">{t("student.duration")}</legend>
                        <div className="segmented">
                          {DURATIONS.map((d) => {
                            const tooLongForLab = d > untilClose;
                            const overWeekly = d > remainingMinutes;
                            const disabled = tooLongForLab || overWeekly;
                            return (
                              <label
                                key={d}
                                className={`segment ${d === duration ? "is-checked" : ""} ${disabled ? "is-disabled" : ""}`}
                                title={
                                  tooLongForLab
                                    ? t("student.durLabCloses", { time: fromMinutes(selectedOption?.shiftEnd ?? 0) })
                                    : overWeekly
                                      ? t("student.durWeekly")
                                      : undefined
                                }
                              >
                                <input
                                  type="radio"
                                  name="duration"
                                  className="sr-only"
                                  checked={d === duration}
                                  disabled={disabled}
                                  onChange={() => setDuration(d)}
                                />
                                {formatDuration(d)}
                              </label>
                            );
                          })}
                        </div>
                      </fieldset>
                      <p className="time-summary" aria-live="polite">
                        <Icon name="clock" size={16} />
                        <strong className="tabular">{formatTimeRange(start, end)}</strong>
                        <span className="muted">· {formatDuration(duration)}</span>
                      </p>
                    </div>
                  )}
                  {remainingMinutes < RESERVATION_MAX_MINUTES && (
                    <p className="field-hint">
                      {remainingMinutes <= 0
                        ? t("student.weeklyExhausted")
                        : t("student.weeklyRemaining", { left: formatDuration(remainingMinutes) })}
                    </p>
                  )}
                </Section>

                <Section
                  step={3}
                  title={t("student.step.station")}
                  description={
                    start
                      ? t("student.step.stationDesc", { free: freeCount, total: machines.length, range: formatTimeRange(start, end) })
                      : t("student.step.stationNoSlot")
                  }
                >
                  <FloorplanLegend
                    label={t("fp.legend")}
                    items={[
                      { state: "available", text: t("fp.available") },
                      { state: "selected", text: t("fp.selected") },
                      { state: "busy", text: t("fp.busy") },
                      { state: "oos", text: t("fp.oos") },
                    ]}
                  />
                  {lab && (
                    <div className={`fp-wrap ${start ? "" : "is-disabled"}`}>
                      <LabFloorplan
                        labId={lab.lab_id}
                        machines={machines}
                        label={t("fp.planOf", { lab: lab.name })}
                        renderTile={(m, monitor) => {
                          const state = stationState(m.machine_id, m.status);
                          const n = stationNumber(m.code);
                          const disabled = !start || state === "oos" || state === "busy" || state === "mine";
                          return (
                            <StationTile
                              key={m.machine_id}
                              machine={m}
                              monitor={monitor}
                              state={state}
                              disabled={disabled}
                              pressed={state === "selected"}
                              label={`${t("common.station")} ${n} (${m.code}): ${t(`fp.state.${state}` as const)}`}
                              onClick={() => setMachineId(m.machine_id === machineId ? null : m.machine_id)}
                            />
                          );
                        }}
                      />
                    </div>
                  )}
                </Section>
              </div>

              <aside className="booking-aside" aria-label={t("student.summary")}>
                <Section title={t("student.summary")} className="sticky">
                  <KeyValue
                    items={[
                      { label: t("common.laboratory"), value: lab ? `${lab.name}` : "—" },
                      { label: t("student.date"), value: formatDateLong(date, lang) },
                      { label: t("student.time"), value: start ? `${formatTimeRange(start, end)} (${formatDuration(duration)})` : "—" },
                      {
                        label: t("common.station"),
                        value: selectedMachine ? (
                          <span>
                            {stationNumber(selectedMachine.code)} <span className="muted mono small">{selectedMachine.code}</span>
                          </span>
                        ) : (
                          <span className="muted">{t("student.pickOnPlan")}</span>
                        ),
                      },
                    ]}
                  />
                  <Checklist label={t("student.checksLabel")} items={checks} />
                  {error && (
                    <Callout tone="danger" live="assertive" title={error.title}>
                      {error.hint}
                    </Callout>
                  )}
                  <button
                    type="button"
                    className="btn btn-primary btn-lg btn-block"
                    disabled={!canSubmit || submitting}
                    onClick={() => void submit()}
                    aria-describedby="booking-cta-hint"
                  >
                    {submitting ? t("common.working") : t("student.confirm")}
                  </button>
                  <p className="field-hint center" id="booking-cta-hint">
                    {canSubmit ? t("student.confirmHint", { min: NO_SHOW_GRACE_MINUTES }) : t("student.confirmBlocked")}
                  </p>
                </Section>
              </aside>
            </div>
          )}
        </TabPanel>
      )}

      {tab === "mine" && (
        <TabPanel idPrefix="student" id="mine">
          <Section title={t("student.tab.mine")} description={t("student.mineDesc")}>
            {mine.length === 0 ? (
              <EmptyState
                icon="calendar"
                title={t("student.mineEmpty")}
                action={
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => setTab("book")}>
                    {t("student.tab.book")}
                  </button>
                }
              />
            ) : (
              <ul className="res-list">
                {mine.map((r) => {
                  const st = RES_STATUS[r.status];
                  const m = data.machines.find((x) => x.machine_id === r.machine_id);
                  return (
                    <li key={r.reservation_id} className="res-item">
                      <div className="res-when">
                        <span className="res-date">{formatDateShort(r.day_date, lang)}</span>
                        <span className="res-time tabular">{formatTimeRange(r.start_time, r.end_time)}</span>
                      </div>
                      <div className="res-what">
                        <span className="res-lab">{labName(data, r.lab_id)}</span>
                        <span className="muted small">
                          {t("common.station")} {m ? stationNumber(m.code) : r.machine_id} · {formatHours(r.duration_hours, lang)}
                        </span>
                        {r.status === "RELEASED_NO_SHOW" && <span className="small text-danger">{t("res.why.noShow")}</span>}
                        {r.status === "CANCELLED_BY_SYSTEM" && <span className="small text-warning">{t("res.why.system")}</span>}
                      </div>
                      <Badge tone={st.tone}>{t(st.key)}</Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </Section>
        </TabPanel>
      )}
    </>
  );
}

/* ------------------------------------------------------------------------ */

function ActiveReservation({
  r,
  data,
  busy,
  onAction,
}: {
  r: ReservationDTO;
  data: StateSnapshotResponse;
  busy: string | null;
  onAction: (kind: "checkin" | "cancel" | "complete") => void;
}) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const m = data.machines.find((x) => x.machine_id === r.machine_id);
  const left = minutesUntilRelease(r, now);
  const startMin = toMinutes(r.start_time);
  const deadline = fromMinutes(startMin + NO_SHOW_GRACE_MINUTES);
  const canCheckIn =
    r.status === "ACTIVE" &&
    r.day_date === now.date &&
    now.minutes >= startMin - NO_SHOW_GRACE_MINUTES &&
    !r.is_no_show_now;
  const st = RES_STATUS[r.status];
  return (
    <section className="active-res" aria-labelledby="active-res-title">
      <div className="active-res-main">
        <div className="active-res-head">
          <h2 id="active-res-title" className="card-title">
            {t("student.activeTitle")}
          </h2>
          <Badge tone={st.tone}>{t(st.key)}</Badge>
        </div>
        <p className="active-res-what">
          <span className="active-res-station">
            {t("common.station")} {m ? stationNumber(m.code) : r.machine_id}
          </span>
          <span>{labName(data, r.lab_id)}</span>
        </p>
        <p className="active-res-when">
          <Icon name="calendar" size={16} />
          {formatDateLong(r.day_date, lang)} · <strong className="tabular">{formatTimeRange(r.start_time, r.end_time)}</strong>
        </p>
        {r.status === "ACTIVE" && !r.is_no_show_now && (
          <p className="active-res-note">
            <Icon name="alert" size={16} />
            {left !== null && Number.isFinite(left) && left <= 60 && left >= 0
              ? t("student.releaseIn", { min: left, time: deadline })
              : t("student.arriveBy", { time: deadline, date: formatDateShort(r.day_date, lang) })}
          </p>
        )}
        {r.is_no_show_now && (
          <p className="active-res-note text-danger">
            <Icon name="xCircle" size={16} />
            {t("student.graceOver")}
          </p>
        )}
      </div>
      <div className="active-res-actions">
        {r.status === "ACTIVE" && (
          <>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!canCheckIn || busy !== null}
              onClick={() => onAction("checkin")}
              title={canCheckIn ? undefined : t("student.checkinWindow", { min: NO_SHOW_GRACE_MINUTES })}
            >
              <Icon name="login" />
              {busy === `checkin-${r.reservation_id}` ? t("common.working") : t("student.checkin")}
            </button>
            <button type="button" className="btn btn-secondary" disabled={busy !== null} onClick={() => onAction("cancel")}>
              {busy === `cancel-${r.reservation_id}` ? t("common.working") : t("student.cancel")}
            </button>
          </>
        )}
        {r.status === "CHECKED_IN" && (
          <button type="button" className="btn btn-secondary" disabled={busy !== null} onClick={() => onAction("complete")}>
            <Icon name="logout" />
            {busy === `complete-${r.reservation_id}` ? t("common.working") : t("student.complete")}
          </button>
        )}
        {r.status === "ACTIVE" && !canCheckIn && !r.is_no_show_now && (
          <p className="field-hint">{t("student.checkinWindow", { min: NO_SHOW_GRACE_MINUTES })}</p>
        )}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------------ */

/**
 * Visual day bar: open spans (assistant shifts), closed hours, past time and
 * the selected slot. Mouse users can click an open half-hour; keyboard and
 * screen-reader users use the start-time select (this bar is decorative).
 */
function DayTimeline({
  data,
  labId,
  date,
  start,
  end,
  onPick,
}: {
  data: StateSnapshotResponse;
  labId: string;
  date: string;
  start: number | null;
  end: number | null;
  onPick: (minutes: number) => void;
}) {
  const { t } = useLanguage();
  const now = getNow(data);
  const span = DAY_END_MINUTES - DAY_START_MINUTES;
  const pct = (m: number) => `${((Math.min(Math.max(m, DAY_START_MINUTES), DAY_END_MINUTES) - DAY_START_MINUTES) / span) * 100}%`;
  const shifts = scheduledShiftsFor(data, labId, date);
  const pastEnd = date < now.date ? DAY_END_MINUTES : date === now.date ? now.minutes : DAY_START_MINUTES;
  const hours = Array.from({ length: span / 60 + 1 }, (_, i) => DAY_START_MINUTES + i * 60);
  const summary = shifts.length
    ? t("student.timelineOpen", { ranges: shifts.map((s) => formatTimeRange(s.start_time, s.end_time)).join(", ") })
    : t("student.dayClosed");
  return (
    <div className="timeline">
      <p className="sr-only">{summary}</p>
      <div
        className="timeline-bar"
        aria-hidden="true"
        onClick={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const ratio = (e.clientX - rect.left) / rect.width;
          const m = DAY_START_MINUTES + Math.floor((ratio * span) / STEP) * STEP;
          onPick(m);
        }}
      >
        {shifts.map((s) => (
          <span
            key={s.shift_id}
            className="timeline-open"
            style={{ left: pct(toMinutes(s.start_time)), width: `calc(${pct(toMinutes(s.end_time))} - ${pct(toMinutes(s.start_time))})` }}
          />
        ))}
        {pastEnd > DAY_START_MINUTES && <span className="timeline-past" style={{ width: pct(pastEnd) }} />}
        {start !== null && end !== null && (
          <span className="timeline-sel" style={{ left: pct(start), width: `calc(${pct(end)} - ${pct(start)})` }} />
        )}
        {date === now.date && now.minutes > DAY_START_MINUTES && now.minutes < DAY_END_MINUTES && (
          <span className="timeline-now" style={{ left: pct(now.minutes) }} />
        )}
      </div>
      <div className="timeline-scale" aria-hidden="true">
        {hours.map((h, i) => (
          <span key={h} style={{ left: pct(h) }} className={i % 2 ? "minor" : ""}>
            {fromMinutes(h)}
          </span>
        ))}
      </div>
      <div className="timeline-key" aria-hidden="true">
        <span><i className="k-open" /> {t("student.key.open")}</span>
        <span><i className="k-closed" /> {t("student.key.closed")}</span>
        <span><i className="k-sel" /> {t("student.key.sel")}</span>
      </div>
    </div>
  );
}
