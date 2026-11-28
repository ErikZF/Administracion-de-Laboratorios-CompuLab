import { useEffect, useId, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";
import type { TranslationKey } from "../i18n/translations";
import type { ShiftDTO, ShiftStatus, StateSnapshotResponse } from "../types/api";
import { describeError, type FriendlyError } from "../utils/errors";
import {
  cleanName,
  formatDateLong,
  formatDateShort,
  formatDayOfMonth,
  formatHours,
  formatTimeRange,
  formatWeekdayShort,
  shortName,
} from "../utils/format";
import {
  DAY_END_MINUTES,
  DAY_START_MINUTES,
  assistantWeekHours,
  evaluateShift,
  getNow,
  labName,
  type ShiftEvaluation,
} from "../utils/rules";
import { addDays, fromMinutes, isoWeekOf, toMinutes, weekStart } from "../utils/time";
import { Icon } from "./Icon";
import type { ShowToast } from "./ToastRegion";
import { Badge, Callout, Checklist, EmptyState, Meter, RuleStrip, Section, type CheckItem, type Tone } from "./ui";

const HOUR_PX = 36;
/** 24-hour half-hour options (07:00–22:00): avoids locale-dependent 12 h time pickers. */
const TIME_OPTIONS = Array.from(
  { length: (DAY_END_MINUTES - DAY_START_MINUTES) / 30 + 1 },
  (_, i) => fromMinutes(DAY_START_MINUTES + i * 30)
);
const SHIFT_STATUS: Record<ShiftStatus, { key: TranslationKey; tone: Tone }> = {
  SCHEDULED: { key: "shift.status.SCHEDULED", tone: "accent" },
  COMPLETED: { key: "shift.status.COMPLETED", tone: "success" },
  UNCOVERED: { key: "shift.status.UNCOVERED", tone: "danger" },
};

interface PlannerProps {
  data: StateSnapshotResponse;
  coordinatorId: string;
  /** Labs this coordinator may manage (one for a lab coordinator, all for support). */
  labIds: string[];
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
}

export function SchedulePlanner({ data, coordinatorId, labIds, onRefresh, onToast }: PlannerProps) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const isSupport = labIds.length > 1;
  const [labId, setLabId] = useState(labIds[0] ?? "");
  const [week, setWeek] = useState(() => weekStart(now.date));
  const [assistantId, setAssistantId] = useState("");
  const [date, setDate] = useState(now.date);
  const [start, setStart] = useState("13:00");
  const [end, setEnd] = useState("17:00");
  const [accepted, setAccepted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<FriendlyError | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);
  const ids = { lab: useId(), asst: useId(), date: useId(), start: useId(), end: useId(), accept: useId() };

  useEffect(() => setError(null), [labId, assistantId, date, start, end, accepted]);
  useEffect(() => setAccepted(false), [assistantId, labId, date, start, end]);

  const lab = data.labs.find((l) => l.lab_id === labId);
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDays(week, i)), [week]);
  const assistant = data.assistants.find((a) => a.assistant_id === assistantId);
  const draft = { labId, assistantId, date, start, end, accepted };
  const evaluation = evaluateShift(data, draft);
  const draftWeek = isoWeekOf(date || now.date);

  const weekShifts = data.shifts.filter((s) => s.lab_id === labId && days.includes(s.day_date));
  const otherLabShifts = assistant
    ? data.shifts.filter((s) => s.assistant_id === assistant.assistant_id && s.lab_id !== labId && days.includes(s.day_date))
    : [];
  const scheduledHours = weekShifts.filter((s) => s.status !== "UNCOVERED").reduce((sum, s) => sum + s.duration_hours, 0);
  const uncovered = weekShifts.filter((s) => s.status === "UNCOVERED");
  const emptyDays = days.filter((d) => !weekShifts.some((s) => s.day_date === d));

  const assistantsSorted = [...data.assistants].sort((a, b) => {
    if (a.status !== b.status) return a.status === "ACTIVE" ? -1 : 1;
    const aHere = a.availability.some((x) => x.lab_id === labId) ? 0 : 1;
    const bHere = b.availability.some((x) => x.lab_id === labId) ? 0 : 1;
    return aHere - bHere || a.full_name.localeCompare(b.full_name);
  });

  const checks = buildChecks(evaluation, t, lang, data, lab?.name ?? labId, isSupport, accepted);

  const submit = async () => {
    if (!evaluation?.valid || !assistant) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await apiClient.assignShift({
        coordinator_id: coordinatorId,
        lab_id: labId,
        assistant_id: assistant.assistant_id,
        day_date: date,
        start_time: start,
        end_time: end,
        assistant_accepted_override: accepted,
      });
      await onRefresh();
      setHighlight(res.shift.shift_id);
      setWeek(weekStart(res.shift.day_date));
      onToast(t("plan.toast.assigned"), {
        kind: "success",
        detail: `${cleanName(assistant.full_name)} · ${labName(data, labId)} · ${formatDateShort(date, lang)} ${formatTimeRange(start, end)}`,
      });
    } catch (err) {
      setError(describeError(err, t, "shift"));
    } finally {
      setSubmitting(false);
    }
  };

  const fillFromBlock = (weekday: number, s: string, e: string) => {
    const base = weekStart(date || now.date);
    let candidate = addDays(base, weekday);
    if (candidate < now.date) candidate = addDays(candidate, 7);
    setDate(candidate);
    setStart(s);
    // Suggest a typical 4 h shift inside the block; the end stays editable.
    setEnd(fromMinutes(Math.min(toMinutes(e), toMinutes(s) + 4 * 60)));
    setWeek(weekStart(candidate));
  };

  const pickSlot = (day: string, minutes: number) => {
    const s = Math.max(DAY_START_MINUTES, Math.min(minutes, DAY_END_MINUTES - 60));
    setDate(day);
    setStart(fromMinutes(s));
    setEnd(fromMinutes(Math.min(s + 4 * 60, DAY_END_MINUTES)));
    document.getElementById(ids.asst)?.focus();
  };

  const draftInView = evaluation && !evaluation.timeError && days.includes(date);

  return (
    <div className="planner">
      <RuleStrip
        label={t("plan.rulesLabel")}
        rules={[
          { icon: "x", text: t("plan.rule.overlap") },
          { icon: "clock", text: t("plan.rule.cap") },
          { icon: "calendar", text: t("plan.rule.availability") },
          { icon: "user", text: t("plan.rule.active") },
        ]}
      />

      <div className="planner-toolbar">
        {isSupport ? (
          <div className="field field-inline">
            <label htmlFor={ids.lab} className="label">
              {t("common.laboratory")}
            </label>
            <select id={ids.lab} className="input" value={labId} onChange={(e) => setLabId(e.target.value)}>
              {labIds.map((id) => {
                const l = data.labs.find((x) => x.lab_id === id);
                return (
                  <option key={id} value={id}>
                    {l ? `${l.name} — ${l.campus}` : id}
                  </option>
                );
              })}
            </select>
          </div>
        ) : (
          <p className="scope-note">
            <Icon name="lock" size={14} />
            {t("plan.scopeLab", { lab: lab?.name ?? labId })}
          </p>
        )}
        <div className="week-nav" role="group" aria-label={t("plan.weekNav")}>
          <button type="button" className="icon-btn" onClick={() => setWeek(addDays(week, -7))} aria-label={t("plan.prevWeek")}>
            <Icon name="chevronLeft" size={18} />
          </button>
          <span className="week-label" aria-live="polite">
            <strong>{t("common.week", { week: isoWeekOf(week)[1] })}</strong>
            <span className="muted">
              {formatDateShort(days[0], lang)} – {formatDateShort(days[6], lang)}
            </span>
          </span>
          <button type="button" className="icon-btn" onClick={() => setWeek(addDays(week, 7))} aria-label={t("plan.nextWeek")}>
            <Icon name="chevronRight" size={18} />
          </button>
          {week !== weekStart(now.date) && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWeek(weekStart(now.date))}>
              {t("plan.thisWeek")}
            </button>
          )}
        </div>
      </div>

      <div className="planner-grid">
        <Section
          className="planner-calendar"
          title={t("plan.calendarTitle", { lab: lab?.name ?? labId })}
          description={t("plan.calendarDesc")}
          actions={
            <div className="badge-row">
              <Badge tone="neutral">{t("plan.summary.shifts", { n: weekShifts.length })}</Badge>
              <Badge tone="neutral">{t("plan.summary.hours", { h: formatHours(scheduledHours, lang) })}</Badge>
              <Badge tone={uncovered.length ? "danger" : "neutral"}>{t("plan.summary.uncovered", { n: uncovered.length })}</Badge>
            </div>
          }
        >
          {emptyDays.length > 0 && (
            <p className="field-hint">
              <Icon name="alert" size={14} />{" "}
              {t("plan.emptyDays", { days: emptyDays.map((d) => formatWeekdayShort(d, lang)).join(", ") })}
            </p>
          )}

          <div className="cal" style={{ ["--hour-px" as string]: `${HOUR_PX}px` }}>
            <div className="cal-head" aria-hidden="true">
              <span />
              {days.map((d) => (
                <span key={d} className={`cal-day-head ${d === now.date ? "is-today" : ""}`}>
                  <span className="cal-wd">{formatWeekdayShort(d, lang)}</span>
                  <span className="cal-dn">{formatDayOfMonth(d)}</span>
                </span>
              ))}
            </div>
            <div className="cal-body">
              <div className="cal-hours" aria-hidden="true">
                {Array.from({ length: (DAY_END_MINUTES - DAY_START_MINUTES) / 60 }, (_, i) => (
                  <span key={i}>{fromMinutes(DAY_START_MINUTES + i * 60)}</span>
                ))}
              </div>
              {days.map((d) => {
                const items = weekShifts.filter((s) => s.day_date === d);
                const ghosts = otherLabShifts.filter((s) => s.day_date === d);
                return (
                  <div
                    key={d}
                    className={`cal-col ${d === now.date ? "is-today" : ""} ${d < now.date ? "is-past" : ""}`}
                    onClick={(e) => {
                      if ((e.target as HTMLElement).closest(".cal-block")) return;
                      const rect = e.currentTarget.getBoundingClientRect();
                      const minutes = DAY_START_MINUTES + Math.floor(((e.clientY - rect.top) / HOUR_PX) * 2) * 30;
                      pickSlot(d, minutes);
                    }}
                  >
                    <ol className="cal-list" aria-label={formatDateLong(d, lang)}>
                      {items.length === 0 && <li className="sr-only">{t("plan.noShiftsDay")}</li>}
                      {items.map((s) => (
                        <CalBlock key={s.shift_id} shift={s} data={data} highlight={s.shift_id === highlight} />
                      ))}
                      {ghosts.map((s) => (
                        <CalBlock key={s.shift_id} shift={s} data={data} ghost />
                      ))}
                    </ol>
                    {draftInView && date === d && (
                      <span
                        className={`cal-draft ${evaluation.valid ? "is-valid" : "is-invalid"}`}
                        style={blockStyle(toMinutes(start), toMinutes(end))}
                        aria-hidden="true"
                      >
                        {t("plan.draft")}
                      </span>
                    )}
                    {d === now.date && now.minutes >= DAY_START_MINUTES && now.minutes < DAY_END_MINUTES && (
                      <span className="cal-now" style={{ top: ((now.minutes - DAY_START_MINUTES) / 60) * HOUR_PX }} aria-hidden="true" />
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="agenda">
            {days.map((d) => {
              const items = [...weekShifts.filter((s) => s.day_date === d)].sort((a, b) => a.start_time.localeCompare(b.start_time));
              return (
                <div key={d} className="agenda-day">
                  <p className={`agenda-date ${d === now.date ? "is-today" : ""}`}>{formatDateShort(d, lang)}</p>
                  {items.length === 0 ? (
                    <p className="muted small">{t("plan.noShiftsDay")}</p>
                  ) : (
                    <ul className="shift-list">
                      {items.map((s) => {
                        const a = data.assistants.find((x) => x.assistant_id === s.assistant_id);
                        const st = SHIFT_STATUS[s.status];
                        return (
                          <li key={s.shift_id} className={`shift-item ${s.shift_id === highlight ? "is-new" : ""}`}>
                            <div>
                              <p className="shift-item-date tabular">{formatTimeRange(s.start_time, s.end_time)}</p>
                              <p className="muted small">{cleanName(a?.full_name) || s.assistant_id}</p>
                            </div>
                            <div className="shift-item-right">
                              {s.qualifies_for_surcharge && (
                                <Badge tone="surcharge" icon="moonStar">
                                  {t("common.surchargeShort")}
                                </Badge>
                              )}
                              {s.status !== "SCHEDULED" && <Badge tone={st.tone}>{t(st.key)}</Badge>}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>

          <ul className="cal-legend" aria-label={t("plan.legend")}>
            <li>
              <span className="swatch swatch-shift" /> {t("plan.legend.shift")}
            </li>
            <li>
              <span className="swatch swatch-surcharge" /> {t("plan.legend.surcharge")}
            </li>
            <li>
              <span className="swatch swatch-ghost" /> {t("plan.legend.otherLab")}
            </li>
            <li>
              <span className="swatch swatch-uncovered" /> {t("plan.legend.uncovered")}
            </li>
            <li>
              <span className="swatch swatch-draft" /> {t("plan.legend.draft")}
            </li>
          </ul>
        </Section>

        <Section className="planner-form sticky" title={t("plan.formTitle")} description={t("plan.formDesc")}>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
            noValidate
          >
            <div className="field">
              <label htmlFor={ids.asst} className="label">
                {t("common.assistant")}
              </label>
              <select id={ids.asst} className="input" value={assistantId} onChange={(e) => setAssistantId(e.target.value)}>
                <option value="">{t("plan.pickAssistant")}</option>
                {assistantsSorted.map((a) => {
                  const hours = assistantWeekHours(data, a.assistant_id, draftWeek);
                  const inactive = a.status !== "ACTIVE";
                  return (
                    <option key={a.assistant_id} value={a.assistant_id} disabled={inactive}>
                      {cleanName(a.full_name)} —{" "}
                      {inactive
                        ? t(`asst.status.${a.status}` as const)
                        : t("plan.optionHours", { used: formatHours(hours, lang), cap: a.weekly_hours_cap })}
                    </option>
                  );
                })}
              </select>
              <p className="field-hint">{t("plan.inactiveHidden")}</p>
            </div>

            {assistant && (
              <div className="asst-card">
                <div className="asst-card-head">
                  <span className="asst-card-name">{cleanName(assistant.full_name)}</span>
                  <Badge tone="neutral">{t("common.category", { cat: assistant.category })}</Badge>
                </div>
                <div className="asst-card-meter">
                  <span className="small muted">
                    {t("plan.weekOf", { week: draftWeek[1] })}:{" "}
                    <strong className="tabular">
                      {evaluation && !evaluation.timeError
                        ? t("plan.projected", {
                            used: formatHours(evaluation.weekAssigned, lang),
                            add: formatHours(evaluation.durationHours, lang),
                            cap: assistant.weekly_hours_cap,
                          })
                        : t("common.ofHours", {
                            used: formatHours(assistantWeekHours(data, assistant.assistant_id, draftWeek), lang),
                            max: assistant.weekly_hours_cap,
                          })}
                    </strong>
                  </span>
                  <Meter
                    value={evaluation?.weekAssigned ?? assistantWeekHours(data, assistant.assistant_id, draftWeek)}
                    projected={evaluation && !evaluation.timeError ? evaluation.durationHours : 0}
                    max={assistant.weekly_hours_cap}
                    label={t("plan.capLabel")}
                    valueText={t("common.ofHours", {
                      used: formatHours(evaluation?.projected ?? 0, lang),
                      max: assistant.weekly_hours_cap,
                    })}
                  />
                </div>
                <div>
                  <p className="small muted">{t("plan.availabilityHere", { lab: lab?.name ?? labId })}</p>
                  <div className="avail-list">
                    {assistant.availability.filter((b) => b.lab_id === labId).length === 0 ? (
                      <span className="small muted">{t("plan.noAvailabilityHere")}</span>
                    ) : (
                      assistant.availability
                        .filter((b) => b.lab_id === labId)
                        .sort((a, b) => a.weekday - b.weekday)
                        .map((b, i) => (
                          <button
                            key={i}
                            type="button"
                            className="avail-chip"
                            onClick={() => fillFromBlock(b.weekday, b.start_time, b.end_time)}
                            title={t("plan.useBlock")}
                          >
                            <span>{formatWeekdayShort(addDays(weekStart(now.date), b.weekday), lang)}</span>
                            <span className="tabular">{formatTimeRange(b.start_time, b.end_time)}</span>
                          </button>
                        ))
                    )}
                  </div>
                  {assistant.availability.some((b) => b.lab_id !== labId) && (
                    <p className="small muted avail-other">
                      {t("plan.availabilityOther")}{" "}
                      {[...new Set(assistant.availability.filter((b) => b.lab_id !== labId).map((b) => labName(data, b.lab_id)))].join(", ")}
                    </p>
                  )}
                </div>
              </div>
            )}

            <div className="field-row">
              <div className="field">
                <label htmlFor={ids.date} className="label">
                  {t("common.date")}
                </label>
                <input
                  id={ids.date}
                  className="input"
                  type="date"
                  value={date}
                  onChange={(e) => {
                    setDate(e.target.value);
                    if (e.target.value) setWeek(weekStart(e.target.value));
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor={ids.start} className="label">
                  {t("plan.start")}
                </label>
                <select id={ids.start} className="input tabular" value={start} onChange={(e) => setStart(e.target.value)}>
                  {TIME_OPTIONS.slice(0, -1).map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor={ids.end} className="label">
                  {t("plan.end")}
                </label>
                <select
                  id={ids.end}
                  className="input tabular"
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                  aria-invalid={evaluation?.timeError || undefined}
                >
                  {TIME_OPTIONS.slice(1).map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {date && <p className="field-hint">{formatDateLong(date, lang)}</p>}

            {assistant ? (
              <Checklist label={t("plan.checksLabel")} items={checks} />
            ) : (
              <EmptyState icon="user" title={t("plan.pickAssistantFirst")}>
                {t("plan.pickAssistantBody")}
              </EmptyState>
            )}

            {evaluation?.outsideAvailability && !evaluation.timeError && (
              <label className="ack ack-warning" htmlFor={ids.accept}>
                <input id={ids.accept} type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
                <span>{t("plan.acceptLabel", { name: cleanName(assistant?.full_name) })}</span>
              </label>
            )}

            {error && (
              <Callout tone="danger" live="assertive" title={error.title}>
                {error.hint}
              </Callout>
            )}

            <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={!evaluation?.valid || submitting}>
              <Icon name="plus" />
              {submitting ? t("common.working") : t("plan.submit")}
            </button>
          </form>
        </Section>
      </div>
    </div>
  );
}

function blockStyle(start: number, end: number) {
  const s = Math.max(start, DAY_START_MINUTES);
  const e = Math.min(end, DAY_END_MINUTES);
  return { top: ((s - DAY_START_MINUTES) / 60) * HOUR_PX, height: Math.max(((e - s) / 60) * HOUR_PX - 2, 14) };
}

function CalBlock({
  shift,
  data,
  ghost,
  highlight,
}: {
  shift: ShiftDTO;
  data: StateSnapshotResponse;
  ghost?: boolean;
  highlight?: boolean;
}) {
  const { t } = useLanguage();
  const a = data.assistants.find((x) => x.assistant_id === shift.assistant_id);
  const st = SHIFT_STATUS[shift.status];
  const range = formatTimeRange(shift.start_time, shift.end_time);
  const name = cleanName(a?.full_name) || shift.assistant_id;
  const parts = [
    range,
    ghost ? `${t("plan.legend.otherLab")}: ${labName(data, shift.lab_id)}` : name,
    shift.status !== "SCHEDULED" ? t(st.key) : "",
    shift.qualifies_for_surcharge ? t("common.surchargeShort") : "",
    shift.accepted_outside_availability ? t("shift.accepted") : "",
  ].filter(Boolean);
  const cls = [
    "cal-block",
    ghost ? "is-ghost" : "",
    shift.status === "UNCOVERED" ? "is-uncovered" : "",
    shift.status === "COMPLETED" ? "is-done" : "",
    shift.qualifies_for_surcharge && !ghost ? "is-surcharge" : "",
    highlight ? "is-new" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <li className={cls} style={blockStyle(toMinutes(shift.start_time), toMinutes(shift.end_time))} title={parts.join(" · ")}>
      <span className="sr-only">{parts.join(", ")}</span>
      <span aria-hidden="true" className="cal-block-time tabular">
        {range}
      </span>
      <span aria-hidden="true" className="cal-block-name">
        {ghost ? labName(data, shift.lab_id) : shortName(a?.full_name) || shift.assistant_id}
      </span>
      {shift.qualifies_for_surcharge && !ghost && <Icon name="moonStar" size={11} className="cal-block-icon" />}
    </li>
  );
}

function buildChecks(
  e: ShiftEvaluation | null,
  t: ReturnType<typeof useLanguage>["t"],
  lang: ReturnType<typeof useLanguage>["lang"],
  data: StateSnapshotResponse,
  labLabel: string,
  isSupport: boolean,
  accepted: boolean
): CheckItem[] {
  if (!e) return [];
  const items: CheckItem[] = [
    {
      id: "perm",
      state: "ok",
      label: isSupport ? t("plan.check.permSupport") : t("plan.check.permLab", { lab: labLabel }),
    },
    {
      id: "active",
      state: e.inactive ? "fail" : "ok",
      label: e.inactive ? t("plan.check.inactive") : t("plan.check.active"),
    },
  ];
  if (e.timeError) {
    items.push({ id: "time", state: "fail", label: t("plan.check.time") });
    return items;
  }
  const c = e.assistantConflict;
  items.push({
    id: "overlap",
    state: c || e.labConflict ? "fail" : "ok",
    label: c ? t("plan.check.overlapAsst") : e.labConflict ? t("plan.check.overlapLab") : t("plan.check.noOverlap"),
    detail: c
      ? `${labName(data, c.lab_id)} · ${formatTimeRange(c.start_time, c.end_time)}`
      : e.labConflict
        ? `${cleanName(data.assistants.find((a) => a.assistant_id === e.labConflict!.assistant_id)?.full_name)} · ${formatTimeRange(
            e.labConflict.start_time,
            e.labConflict.end_time
          )}`
        : undefined,
  });
  items.push({
    id: "cap",
    state: e.projected > e.cap ? "fail" : "ok",
    label:
      e.projected > e.cap
        ? t("plan.check.capOver", { over: formatHours(e.projected - e.cap, lang) })
        : t("plan.check.capOk", { left: formatHours(e.cap - e.projected, lang) }),
    detail: t("plan.projected", {
      used: formatHours(e.weekAssigned, lang),
      add: formatHours(e.durationHours, lang),
      cap: e.cap,
    }),
  });
  items.push({
    id: "avail",
    state: e.outsideAvailability ? (accepted ? "ok" : "warn") : "ok",
    label: e.outsideAvailability
      ? accepted
        ? t("plan.check.outsideAccepted")
        : t("plan.check.outside")
      : t("plan.check.inside"),
    detail: e.outsideAvailability && !accepted ? t("plan.check.outsideDetail") : undefined,
  });
  if (e.surcharge.night || e.surcharge.weekend) {
    items.push({
      id: "surcharge",
      state: "info",
      label: t("plan.check.surcharge", { pct: data.tariff_policy?.surcharge_percent ?? 0 }),
      detail: e.surcharge.weekend ? t("plan.check.surchargeWeekend") : t("plan.check.surchargeNight"),
    });
  }
  if (e.inPast) items.push({ id: "past", state: "warn", label: t("plan.check.past") });
  return items;
}
