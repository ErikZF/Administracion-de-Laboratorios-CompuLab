import { useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { Icon } from "../components/Icon";
import { FloorplanLegend, LabFloorplan, StationTile, type StationState } from "../components/LabFloorplan";
import { Dialog } from "../components/Modals";
import type { ShowToast } from "../components/ToastRegion";
import {
  Badge,
  Callout,
  EmptyState,
  KeyValue,
  Meter,
  PageHeader,
  Section,
  Status,
  TabPanel,
  Tabs,
} from "../components/ui";
import { useLanguage } from "../i18n/LanguageContext";
import type { MachineDTO, ReservationDTO, ShiftDTO, StateSnapshotResponse } from "../types/api";
import { describeError } from "../utils/errors";
import {
  cleanName,
  formatDateLong,
  formatDateShort,
  formatDuration,
  formatHours,
  formatMonth,
  formatTimeRange,
  stationNumber,
} from "../utils/format";
import { NO_SHOW_GRACE_MINUTES, assistantWeekHours, getNow, labName } from "../utils/rules";
import { compareDateTime, diffMinutes, fromMinutes, toMinutes } from "../utils/time";
import { RES_STATUS } from "./StudentView";

interface ViewProps {
  data: StateSnapshotResponse;
  personaId: string;
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
}

const STATUS_KEY = {
  ACTIVE: "asst.status.ACTIVE",
  RESIGNED: "asst.status.RESIGNED",
  DISMISSED: "asst.status.DISMISSED",
} as const;

/** How early an assistant may clock in before the scheduled start. */
const EARLY_CHECKIN_MINUTES = 15;

export function AssistantView({ data, personaId, onRefresh, onToast }: ViewProps) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const me = data.assistants.find((a) => a.assistant_id === personaId);
  const [tab, setTab] = useState<"shift" | "machines" | "hours">("shift");
  const [busy, setBusy] = useState<string | null>(null);
  const [stationOpen, setStationOpen] = useState<MachineDTO | null>(null);

  const myShifts = useMemo(
    () =>
      data.shifts
        .filter((s) => s.assistant_id === personaId)
        .sort((a, b) => compareDateTime(a.day_date, toMinutes(a.start_time), b.day_date, toMinutes(b.start_time))),
    [data.shifts, personaId]
  );
  const openRecord = data.attendance_records.find((r) => r.assistant_id === personaId && !r.is_closed);
  const openRecordShift = openRecord ? data.shifts.find((s) => s.shift_id === openRecord.shift_id) : undefined;
  const currentShift = myShifts.find(
    (s) =>
      s.status === "SCHEDULED" &&
      s.day_date === now.date &&
      toMinutes(s.start_time) - EARLY_CHECKIN_MINUTES <= now.minutes &&
      now.minutes < toMinutes(s.end_time)
  );
  const upcoming = myShifts.filter(
    (s) => s.status === "SCHEDULED" && compareDateTime(s.day_date, toMinutes(s.start_time), now.date, now.minutes) > 0
  );
  const focusShift: ShiftDTO | undefined = openRecordShift ?? currentShift ?? upcoming[0];
  const onDuty = Boolean(openRecord || currentShift);
  const dutyLabId = openRecord?.lab_id ?? currentShift?.lab_id;
  const dutyLab = data.labs.find((l) => l.lab_id === dutyLabId);
  const weekHours = me ? assistantWeekHours(data, me.assistant_id, now.week) : 0;

  const markAttendance = async (action: "checkin" | "checkout") => {
    if (!me) return;
    setBusy(action);
    try {
      const res = await apiClient.markAttendance({
        assistant_id: me.assistant_id,
        action,
        shift_id: action === "checkin" ? currentShift?.shift_id : openRecord?.shift_id,
      });
      await onRefresh();
      if (action === "checkin") {
        onToast(t("asst.toast.in", { time: res.attendance.check_in.slice(11, 16) }), { kind: "success" });
      } else {
        onToast(t("asst.toast.out", { hours: formatHours(res.attendance.worked_hours, lang) }), { kind: "success" });
      }
    } catch (err) {
      const e = describeError(err, t, "attendance");
      onToast(e.title, { kind: "error", detail: e.hint });
    } finally {
      setBusy(null);
    }
  };

  const todaysReservations = dutyLabId
    ? data.reservations
        .filter((r) => r.lab_id === dutyLabId && r.day_date === now.date)
        .sort((a, b) => a.start_time.localeCompare(b.start_time))
    : [];
  const noShows = todaysReservations.filter((r) => r.is_no_show_now);

  const confirmArrival = async (r: ReservationDTO) => {
    setBusy(`arrive-${r.reservation_id}`);
    try {
      await apiClient.checkinReservation({ reservation_id: r.reservation_id });
      await onRefresh();
      onToast(t("asst.toast.arrived"), { kind: "success" });
    } catch (err) {
      const e = describeError(err, t, "reservation");
      onToast(e.title, { kind: "error", detail: e.hint });
    } finally {
      setBusy(null);
    }
  };

  const releaseNoShows = async () => {
    setBusy("release");
    try {
      const res = await apiClient.releaseNoShows();
      await onRefresh();
      onToast(
        res.released_count === 0 ? t("asst.toast.releasedNone") : t("asst.toast.released", { n: res.released_count }),
        { kind: res.released_count ? "success" : "info", detail: res.released_count ? t("asst.toast.releasedDetail") : undefined }
      );
    } catch (err) {
      const e = describeError(err, t);
      onToast(e.title, { kind: "error", detail: e.hint });
    } finally {
      setBusy(null);
    }
  };

  const toggleMachine = async (m: MachineDTO, undo = false) => {
    if (!me) return;
    setBusy(`machine-${m.machine_id}`);
    try {
      const res = await apiClient.toggleMachineStatus({ machine_id: m.machine_id, actor_id: me.assistant_id });
      await onRefresh();
      setStationOpen(null);
      if (undo) {
        onToast(t("asst.toast.reverted", { n: stationNumber(m.code) }), { kind: "info" });
        return;
      }
      const cancelled = res.cancelled_reservation_ids?.length ?? 0;
      const nowOos = res.machine.status === "OUT_OF_SERVICE";
      onToast(nowOos ? t("asst.toast.oos", { n: stationNumber(m.code) }) : t("asst.toast.repaired", { n: stationNumber(m.code) }), {
        kind: nowOos ? "warning" : "success",
        detail: cancelled ? t("asst.toast.cancelledRes", { n: cancelled }) : undefined,
        // Undo is only offered when nothing else was affected (cancelled bookings can't be restored).
        onUndo: cancelled ? undefined : () => toggleMachine(res.machine, true),
      });
    } catch (err) {
      const e = describeError(err, t, "machine");
      onToast(e.title, { kind: "error", detail: e.hint });
    } finally {
      setBusy(null);
    }
  };

  if (!me) {
    return <EmptyState icon="user" title={t("asst.notFound")} />;
  }

  const statusTone = me.status === "ACTIVE" ? "success" : "danger";
  const monthPrefix = now.date.slice(0, 7);
  const monthRecords = data.attendance_records
    .filter((r) => r.assistant_id === me.assistant_id)
    .sort((a, b) => b.check_in.localeCompare(a.check_in));
  const months = [...new Set(monthRecords.map((r) => r.check_in.slice(0, 7)))].sort().reverse();
  if (!months.includes(monthPrefix)) months.unshift(monthPrefix);

  return (
    <>
      <PageHeader
        title={t("asst.title", { name: cleanName(me.full_name).split(" ")[0] })}
        subtitle={t("asst.subtitle")}
        aside={
          <div className="header-meter">
            <div className="header-meter-text">
              <span className="muted small">
                {t("asst.weekLoad")} · {t("common.category", { cat: me.category })}
              </span>
              <strong className="tabular">{t("common.ofHours", { used: formatHours(weekHours, lang), max: me.weekly_hours_cap })}</strong>
            </div>
            <Meter
              value={weekHours}
              max={me.weekly_hours_cap}
              label={t("asst.weekLoad")}
              valueText={t("common.ofHours", { used: formatHours(weekHours, lang), max: me.weekly_hours_cap })}
            />
          </div>
        }
      />

      {me.status !== "ACTIVE" && (
        <Callout tone="danger" title={t("asst.inactiveTitle", { status: t(STATUS_KEY[me.status]) })}>
          {t("asst.inactiveBody")}
        </Callout>
      )}

      <Tabs
        idPrefix="asst"
        label={t("asst.tabsLabel")}
        value={tab}
        onChange={setTab}
        items={[
          { id: "shift", label: t("asst.tab.shift"), icon: "clock" },
          { id: "machines", label: t("asst.tab.machines"), icon: "monitor" },
          { id: "hours", label: t("asst.tab.hours"), icon: "history" },
        ]}
      />

      {tab === "shift" && (
        <TabPanel idPrefix="asst" id="shift">
          <div className="grid-main-side">
            <div className="stack">
              <section className={`duty ${onDuty ? "is-on" : ""}`} aria-labelledby="duty-title">
                {focusShift ? (
                  <>
                    <div className="duty-head">
                      <p className="eyebrow" id="duty-title">
                        {openRecord ? t("asst.duty.inProgress") : currentShift ? t("asst.duty.now") : t("asst.duty.next")}
                      </p>
                      <div className="badge-row">
                        {focusShift.qualifies_for_surcharge && (
                          <Badge tone="surcharge" icon="moonStar">
                            {t("common.surcharge")}
                          </Badge>
                        )}
                        {focusShift.accepted_outside_availability && <Badge tone="info">{t("shift.accepted")}</Badge>}
                      </div>
                    </div>
                    <h2 className="duty-lab">{labName(data, focusShift.lab_id)}</h2>
                    <p className="duty-when">
                      {formatDateLong(focusShift.day_date, lang)} ·{" "}
                      <strong className="tabular">{formatTimeRange(focusShift.start_time, focusShift.end_time)}</strong>
                    </p>
                    <div className="duty-status" aria-live="polite">
                      {openRecord ? (
                        <Status tone="success">
                          {t("asst.checkedInAt", {
                            time: openRecord.check_in.slice(11, 16),
                            elapsed: formatDuration(Math.max(0, diffMinutes(openRecord.check_in, data.clock.slice(0, 16)))),
                          })}
                        </Status>
                      ) : (
                        <Status tone="neutral">{t("asst.notCheckedIn")}</Status>
                      )}
                    </div>
                    <div className="duty-actions">
                      {openRecord ? (
                        <button
                          type="button"
                          className="btn btn-danger btn-xl"
                          disabled={busy !== null || diffMinutes(openRecord.check_in, data.clock.slice(0, 16)) <= 0}
                          title={diffMinutes(openRecord.check_in, data.clock.slice(0, 16)) <= 0 ? t("err.checkout.hint") : undefined}
                          onClick={() => void markAttendance("checkout")}
                        >
                          <Icon name="logout" size={20} />
                          {busy === "checkout" ? t("common.working") : t("asst.checkout")}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-primary btn-xl"
                          disabled={!currentShift || busy !== null || me.status !== "ACTIVE"}
                          onClick={() => void markAttendance("checkin")}
                        >
                          <Icon name="login" size={20} />
                          {busy === "checkin" ? t("common.working") : t("asst.checkin")}
                        </button>
                      )}
                      {openRecord && diffMinutes(openRecord.check_in, data.clock.slice(0, 16)) <= 0 && (
                        <p className="field-hint">{t("err.checkout.hint")}</p>
                      )}
                      {!openRecord && !currentShift && (
                        <p className="field-hint">
                          {t("asst.checkinFrom", {
                            time: fromMinutes(toMinutes(focusShift.start_time) - EARLY_CHECKIN_MINUTES),
                            date: formatDateShort(focusShift.day_date, lang),
                          })}
                        </p>
                      )}
                    </div>
                    <p className="duty-note">
                      <Icon name="info" size={14} />
                      {t("asst.payNote")}
                    </p>
                  </>
                ) : (
                  <EmptyState icon="calendar" title={t("asst.noShifts")}>
                    {t("asst.noShiftsBody")}
                  </EmptyState>
                )}
              </section>

              {dutyLab && (
                <Section
                  title={t("asst.todayRes", { lab: dutyLab.name })}
                  description={t("asst.todayResDesc", { min: NO_SHOW_GRACE_MINUTES })}
                  actions={
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={busy !== null || noShows.length === 0}
                      onClick={() => void releaseNoShows()}
                    >
                      <Icon name="ban" size={14} />
                      {t("asst.releaseBtn", { n: noShows.length })}
                    </button>
                  }
                >
                  {todaysReservations.length === 0 ? (
                    <EmptyState icon="calendar" title={t("asst.noResToday")} />
                  ) : (
                    <ul className="res-list">
                      {todaysReservations.map((r) => {
                        const m = data.machines.find((x) => x.machine_id === r.machine_id);
                        const st = RES_STATUS[r.status];
                        const student = data.students.find((s) => s.student_id === r.student_id);
                        const canArrive =
                          r.status === "ACTIVE" && !r.is_no_show_now && now.minutes >= toMinutes(r.start_time) - NO_SHOW_GRACE_MINUTES;
                        return (
                          <li key={r.reservation_id} className={`res-item ${r.is_no_show_now ? "is-alert" : ""}`}>
                            <div className="res-when">
                              <span className="res-date mono">{m ? stationNumber(m.code) : "—"}</span>
                              <span className="res-time tabular">{formatTimeRange(r.start_time, r.end_time)}</span>
                            </div>
                            <div className="res-what">
                              <span className="res-lab">{cleanName(student?.full_name) || r.student_id}</span>
                              <span className="muted small mono">{r.student_id}</span>
                              {r.is_no_show_now && (
                                <span className="small text-danger">{t("asst.noShowLine", { time: fromMinutes(toMinutes(r.start_time) + NO_SHOW_GRACE_MINUTES) })}</span>
                              )}
                            </div>
                            {r.is_no_show_now ? (
                              <Badge tone="danger" icon="alert">
                                {t("asst.noShow")}
                              </Badge>
                            ) : canArrive ? (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                disabled={busy !== null}
                                onClick={() => void confirmArrival(r)}
                              >
                                <Icon name="check" size={14} />
                                {t("asst.confirmArrival")}
                              </button>
                            ) : (
                              <Badge tone={st.tone}>{t(st.key)}</Badge>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </Section>
              )}
            </div>

            <Section title={t("asst.upcoming")} description={t("asst.upcomingDesc")}>
              {upcoming.length === 0 ? (
                <EmptyState icon="calendar" title={t("asst.noUpcoming")} />
              ) : (
                <ul className="shift-list">
                  {upcoming.slice(0, 8).map((s) => (
                    <li key={s.shift_id} className="shift-item">
                      <div>
                        <p className="shift-item-date">{formatDateShort(s.day_date, lang)}</p>
                        <p className="muted small">{labName(data, s.lab_id)}</p>
                      </div>
                      <div className="shift-item-right">
                        <span className="tabular">{formatTimeRange(s.start_time, s.end_time)}</span>
                        {s.qualifies_for_surcharge && (
                          <Badge tone="surcharge" icon="moonStar">
                            {t("common.surchargeShort")}
                          </Badge>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </div>
        </TabPanel>
      )}

      {tab === "machines" && (
        <TabPanel idPrefix="asst" id="machines">
          {!dutyLab ? (
            <Section>
              <EmptyState icon="lock" title={t("asst.machinesOffDuty")}>
                {t("asst.machinesOffDutyBody")}
              </EmptyState>
            </Section>
          ) : (
            <MachinesPanel
              data={data}
              labId={dutyLab.lab_id}
              onOpen={(m) => setStationOpen(m)}
            />
          )}
        </TabPanel>
      )}

      {tab === "hours" && (
        <TabPanel idPrefix="asst" id="hours">
          <div className="stack">
            {months.map((mk) => {
              const recs = monthRecords.filter((r) => r.check_in.startsWith(mk));
              const total = recs.reduce((s, r) => s + r.worked_hours, 0);
              const surcharge = recs.filter((r) => r.qualifies_for_surcharge).reduce((s, r) => s + r.worked_hours, 0);
              const [y, m] = mk.split("-").map(Number);
              const closed = data.closures.some((c) => c.year === y && c.month === m);
              return (
                <Section
                  key={mk}
                  title={formatMonth(y, m, lang)}
                  description={t("asst.hoursDesc")}
                  actions={
                    closed ? (
                      <Badge tone="neutral" icon="lock">
                        {t("closure.closedBadge")}
                      </Badge>
                    ) : (
                      <Badge tone="info">{t("closure.openBadge")}</Badge>
                    )
                  }
                >
                  {recs.length === 0 ? (
                    <EmptyState icon="history" title={t("asst.noRecords")} />
                  ) : (
                    <>
                      <div className="table-wrap">
                        <table className="table table-stack">
                          <caption className="sr-only">{t("asst.recordsCaption", { month: formatMonth(y, m, lang) })}</caption>
                          <thead>
                            <tr>
                              <th scope="col">{t("common.date")}</th>
                              <th scope="col">{t("common.laboratory")}</th>
                              <th scope="col">{t("asst.in")}</th>
                              <th scope="col">{t("asst.out")}</th>
                              <th scope="col" className="num">
                                {t("common.hours")}
                              </th>
                              <th scope="col">{t("asst.condition")}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {recs.map((r) => (
                              <tr key={r.record_id}>
                                <td data-label={t("common.date")}>{formatDateShort(r.check_in.slice(0, 10), lang)}</td>
                                <td data-label={t("common.laboratory")}>{labName(data, r.lab_id)}</td>
                                <td data-label={t("asst.in")} className="tabular">
                                  {r.check_in.slice(11, 16)}
                                </td>
                                <td data-label={t("asst.out")} className="tabular">
                                  {r.check_out ? r.check_out.slice(11, 16) : <Status tone="success">{t("asst.open")}</Status>}
                                </td>
                                <td data-label={t("common.hours")} className="num tabular">
                                  {r.is_closed ? formatHours(r.worked_hours, lang) : "—"}
                                </td>
                                <td data-label={t("asst.condition")}>
                                  {r.qualifies_for_surcharge ? (
                                    <Badge tone="surcharge" icon="moonStar">
                                      {t("common.surchargeShort")}
                                    </Badge>
                                  ) : (
                                    <span className="muted">{t("asst.regular")}</span>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <KeyValue
                        items={[
                          { label: t("asst.totalWorked"), value: <strong>{formatHours(total, lang)}</strong> },
                          { label: t("asst.totalSurcharge"), value: formatHours(surcharge, lang) },
                        ]}
                      />
                    </>
                  )}
                </Section>
              );
            })}
            <p className="field-hint">
              <Icon name="info" size={14} /> {t("asst.statusLine", { status: t(STATUS_KEY[me.status]) })}{" "}
              <Status tone={statusTone}>{t(STATUS_KEY[me.status])}</Status>
            </p>
          </div>
        </TabPanel>
      )}

      {stationOpen && (
        <StationDialog
          data={data}
          machine={stationOpen}
          busy={busy === `machine-${stationOpen.machine_id}`}
          onClose={() => setStationOpen(null)}
          onToggle={() => void toggleMachine(stationOpen)}
        />
      )}
    </>
  );
}

/* ------------------------------------------------------------------------ */

function stateText(state: StationState, t: ReturnType<typeof useLanguage>["t"]): string {
  return state === "oos" ? t("fp.oos") : state === "inuse" ? t("fp.inUse") : t("fp.inService");
}

function machineState(data: StateSnapshotResponse, m: MachineDTO): StationState {
  if (m.status === "OUT_OF_SERVICE") return "oos";
  const now = getNow(data);
  const inUse = data.reservations.some(
    (r) =>
      r.machine_id === m.machine_id &&
      r.status === "CHECKED_IN" &&
      r.day_date === now.date &&
      toMinutes(r.start_time) <= now.minutes &&
      now.minutes < toMinutes(r.end_time)
  );
  return inUse ? "inuse" : "available";
}

function MachinesPanel({
  data,
  labId,
  onOpen,
}: {
  data: StateSnapshotResponse;
  labId: string;
  onOpen: (m: MachineDTO) => void;
}) {
  const { t } = useLanguage();
  const lab = data.labs.find((l) => l.lab_id === labId)!;
  const machines = data.machines.filter((m) => m.lab_id === labId);
  const oos = machines.filter((m) => m.status === "OUT_OF_SERVICE");
  return (
    <Section
      title={t("asst.machinesTitle", { lab: lab.name })}
      description={t("asst.machinesDesc")}
      actions={
        <div className="badge-row">
          <Badge tone="success">{t("asst.inServiceN", { n: machines.length - oos.length })}</Badge>
          <Badge tone={oos.length ? "danger" : "neutral"}>{t("asst.oosN", { n: oos.length })}</Badge>
        </div>
      }
    >
      <FloorplanLegend
        label={t("fp.legend")}
        items={[
          { state: "available", text: t("fp.inService") },
          { state: "inuse", text: t("fp.inUse") },
          { state: "oos", text: t("fp.oos") },
        ]}
      />
      <div className="fp-wrap">
        <LabFloorplan
          labId={labId}
          machines={machines}
          label={t("fp.planOf", { lab: lab.name })}
          stageId="asst-floorplan"
          renderTile={(m, monitor) => {
            const state = machineState(data, m);
            return (
              <StationTile
                key={m.machine_id}
                machine={m}
                monitor={monitor}
                state={state}
                label={`${t("common.station")} ${stationNumber(m.code)} (${m.code}): ${stateText(state, t)}. ${t("asst.tapToManage")}`}
                onClick={() => onOpen(m)}
              />
            );
          }}
        />
      </div>
    </Section>
  );
}

function StationDialog({
  data,
  machine,
  busy,
  onClose,
  onToggle,
}: {
  data: StateSnapshotResponse;
  machine: MachineDTO;
  busy: boolean;
  onClose: () => void;
  onToggle: () => void;
}) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const isOos = machine.status === "OUT_OF_SERVICE";
  const future = data.reservations.filter(
    (r) =>
      r.machine_id === machine.machine_id &&
      r.status === "ACTIVE" &&
      compareDateTime(r.day_date, toMinutes(r.end_time), now.date, now.minutes) > 0
  );
  const state = machineState(data, machine);
  return (
    <Dialog
      open
      onClose={onClose}
      title={`${t("common.station")} ${stationNumber(machine.code)}`}
      description={`${machine.code} · ${labName(data, machine.lab_id)}`}
      icon={isOos ? "wrench" : "monitor"}
      tone={isOos ? "neutral" : future.length ? "warning" : "neutral"}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </button>
          <button type="button" className={`btn ${isOos ? "btn-primary" : "btn-danger"}`} onClick={onToggle} disabled={busy}>
            <Icon name={isOos ? "check" : "wrench"} />
            {busy ? t("common.working") : isOos ? t("asst.markRepaired") : t("asst.markOos")}
          </button>
        </>
      }
    >
      <KeyValue
        items={[
          {
            label: t("common.status"),
            value: <Status tone={isOos ? "danger" : state === "inuse" ? "accent" : "success"}>{stateText(state, t)}</Status>,
          },
          { label: t("asst.futureRes"), value: String(future.length) },
        ]}
      />
      {!isOos && future.length > 0 && (
        <Callout tone="warning" title={t("asst.oosWarnTitle", { n: future.length })}>
          <ul className="plain-list">
            {future.slice(0, 5).map((r) => (
              <li key={r.reservation_id}>
                {formatDateShort(r.day_date, lang)} · {formatTimeRange(r.start_time, r.end_time)}
              </li>
            ))}
          </ul>
          {t("asst.oosWarnBody")}
        </Callout>
      )}
      {!isOos && future.length === 0 && <p className="muted">{t("asst.oosHint")}</p>}
      {isOos && <p className="muted">{t("asst.repairHint")}</p>}
    </Dialog>
  );
}
