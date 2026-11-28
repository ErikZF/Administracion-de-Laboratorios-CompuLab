import { useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import { Icon } from "../components/Icon";
import { ConfirmDialog, CsvPreviewDialog } from "../components/Modals";
import { SchedulePlanner } from "../components/SchedulePlanner";
import type { ShowToast } from "../components/ToastRegion";
import {
  Badge,
  Callout,
  EmptyState,
  KeyValue,
  Meter,
  PageHeader,
  Section,
  Stat,
  TabPanel,
  Tabs,
} from "../components/ui";
import { useLanguage } from "../i18n/LanguageContext";
import type { ClosureDTO, StateSnapshotResponse } from "../types/api";
import { describeError, type FriendlyError } from "../utils/errors";
import {
  cleanName,
  formatDateMedium,
  formatDateShort,
  formatDateTime,
  formatHours,
  formatMoney,
  formatMonth,
  formatNumber,
} from "../utils/format";
import { getNow, listMonths, nextOpening, previewPayroll, type MonthStatus } from "../utils/rules";

interface ViewProps {
  data: StateSnapshotResponse;
  personaId: string;
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
}

type SupportTab = "labs" | "schedule" | "closure";

export function SupportView({ data, personaId, onRefresh, onToast }: ViewProps) {
  const { t } = useLanguage();
  const [tab, setTab] = useState<SupportTab>("labs");
  const [plannerLab, setPlannerLab] = useState<string | null>(null);
  const me = data.coordinators.find((c) => c.coordinator_id === personaId);
  const pendingMonths = listMonths(data).filter((m) => m.ended && !m.closed && m.recordCount > 0).length;

  return (
    <>
      <PageHeader title={t("sup.title")} subtitle={t("sup.subtitle", { name: cleanName(me?.full_name) })} />
      <Tabs
        idPrefix="sup"
        label={t("sup.tabsLabel")}
        value={tab}
        onChange={setTab}
        items={[
          { id: "labs", label: t("sup.tab.labs"), icon: "building" },
          { id: "schedule", label: t("sup.tab.schedule"), icon: "calendar" },
          { id: "closure", label: t("sup.tab.closure"), icon: "coins", count: pendingMonths || undefined },
        ]}
      />
      {tab === "labs" && (
        <TabPanel idPrefix="sup" id="labs">
          <LabsOverview
            data={data}
            onOpenSchedule={(labId) => {
              setPlannerLab(labId);
              setTab("schedule");
            }}
          />
        </TabPanel>
      )}
      {tab === "schedule" && (
        <TabPanel idPrefix="sup" id="schedule">
          <SchedulePlanner
            key={plannerLab ?? "all"}
            data={data}
            coordinatorId={personaId}
            labIds={
              plannerLab
                ? [plannerLab, ...data.labs.map((l) => l.lab_id).filter((id) => id !== plannerLab)]
                : data.labs.map((l) => l.lab_id)
            }
            onRefresh={onRefresh}
            onToast={onToast}
          />
        </TabPanel>
      )}
      {tab === "closure" && (
        <TabPanel idPrefix="sup" id="closure">
          <MonthClosure data={data} personaId={personaId} onRefresh={onRefresh} onToast={onToast} />
        </TabPanel>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- Labs -- */

function LabsOverview({ data, onOpenSchedule }: { data: StateSnapshotResponse; onOpenSchedule: (labId: string) => void }) {
  const { t, lang } = useLanguage();
  const now = getNow(data);
  const m = data.metrics;
  return (
    <div className="stack">
      <div className="stats">
        <Stat
          icon="building"
          label={t("sup.stat.open")}
          value={`${m.open_labs_now} / ${m.total_labs}`}
          hint={m.open_labs_now < m.total_labs ? t("sup.stat.openHint", { n: m.total_labs - m.open_labs_now }) : t("sup.stat.allOpen")}
        />
        <Stat
          icon="monitor"
          label={t("sup.stat.machines")}
          value={`${m.in_service_machines} / ${m.total_machines}`}
          hint={t("sup.stat.oos", { n: m.out_of_service_machines })}
          tone={m.out_of_service_machines ? "warning" : undefined}
        />
        <Stat
          icon="users"
          label={t("sup.stat.reservations")}
          value={formatNumber(m.active_reservations_now, lang)}
          hint={t("sup.stat.noShows", { n: m.eligible_no_shows_now })}
        />
        <Stat
          icon="clock"
          label={t("sup.stat.weekHours", { week: now.week[1] })}
          value={formatHours(m.weekly_reservation_hours, lang)}
          hint={t("sup.stat.shiftHours", { h: formatHours(m.weekly_shift_hours, lang) })}
        />
      </div>

      <Section title={t("sup.labsTitle", { week: now.week[1] })} description={t("sup.labsDesc")}>
        <ul className="lab-grid">
          {data.labs.map((lab) => {
            const responsible = lab.active_shift
              ? data.assistants.find((a) => a.assistant_id === lab.active_shift?.assistant_id)
              : undefined;
            const opening = nextOpening(data, lab.lab_id);
            return (
              <li key={lab.lab_id} className="lab-card">
                <div className="lab-card-head">
                  <div>
                    <h3 className="lab-card-title">{lab.name}</h3>
                    <p className="muted small">{lab.campus}</p>
                  </div>
                  {lab.is_open_now ? (
                    <Badge tone="success" icon="check">
                      {t("lab.openNow")}
                    </Badge>
                  ) : (
                    <Badge tone="neutral" icon="lock">
                      {t("lab.closedNow")}
                    </Badge>
                  )}
                </div>
                <p className="lab-card-line">
                  <Icon name="user" size={14} />
                  {lab.is_open_now && lab.active_shift
                    ? t("lab.attendedBy", { name: cleanName(responsible?.full_name), until: lab.active_shift.end_time })
                    : opening
                      ? t("lab.opensAt", {
                          when: opening.day_date === now.date ? opening.start_time : `${formatDateShort(opening.day_date, lang)} ${opening.start_time}`,
                        })
                      : t("lab.noUpcoming")}
                </p>
                <div className="lab-card-metric">
                  <div className="lab-card-metric-head">
                    <span className="small muted">{t("sup.lab.inService")}</span>
                    <span className="small tabular">
                      {lab.in_service_count} / {lab.total_machines}
                      {lab.out_of_service_count > 0 && (
                        <span className="text-danger"> · {t("sup.lab.oos", { n: lab.out_of_service_count })}</span>
                      )}
                    </span>
                  </div>
                  <Meter
                    size="sm"
                    value={lab.in_service_count}
                    max={lab.total_machines}
                    label={t("sup.lab.inService")}
                    valueText={`${lab.in_service_count} / ${lab.total_machines}`}
                  />
                </div>
                <div className="lab-card-metric">
                  <div className="lab-card-metric-head">
                    <span className="small muted">{t("sup.lab.usage")}</span>
                    <span className="small tabular">
                      {formatNumber(lab.weekly_occupancy_percent, lang, 1)} % ·{" "}
                      {t("sup.lab.usageHours", {
                        res: formatHours(lab.weekly_reserved_hours, lang),
                        open: formatHours(lab.weekly_shift_hours, lang),
                      })}
                    </span>
                  </div>
                  <Meter
                    size="sm"
                    value={lab.weekly_occupancy_percent}
                    max={100}
                    label={t("sup.lab.usage")}
                    valueText={`${formatNumber(lab.weekly_occupancy_percent, lang, 1)} %`}
                  />
                </div>
                <div className="lab-card-foot">
                  <span className="small muted">{t("sup.lab.inUseNow", { n: lab.occupied_machines_now })}</span>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpenSchedule(lab.lab_id)}>
                    {t("sup.lab.schedule")}
                    <Icon name="arrowRight" size={14} />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      </Section>
    </div>
  );
}

/* ------------------------------------------------------------- Closure -- */

function monthState(m: MonthStatus): "closed" | "ready" | "blocked" | "running" | "empty" {
  if (m.closed) return "closed";
  if (!m.ended) return "running";
  if (m.openRecords.length) return "blocked";
  if (!m.recordCount) return "empty";
  return "ready";
}

function MonthClosure({ data, personaId, onRefresh, onToast }: ViewProps) {
  const { t, lang } = useLanguage();
  const months = useMemo(() => listMonths(data), [data]);
  const defaultKey = (months.find((m) => monthState(m) === "ready") ?? months.find((m) => m.closed) ?? months[0])?.key ?? "";
  const [selected, setSelected] = useState(defaultKey);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<FriendlyError | null>(null);
  const [csvOpen, setCsvOpen] = useState(false);

  useEffect(() => {
    if (!months.some((m) => m.key === selected)) setSelected(defaultKey);
  }, [months, selected, defaultKey]);
  useEffect(() => setError(null), [selected]);

  const month = months.find((m) => m.key === selected);
  const closure = month ? data.closures.find((c) => c.year === month.year && c.month === month.month) : undefined;
  const tariff = data.tariff_policy;
  const preview = month && !closure ? previewPayroll(data, month.year, month.month, tariff) : [];
  const previewTotal = preview.reduce((s, l) => s + l.estimatedPay, 0);
  const previewExcess = preview.reduce((s, l) => s + l.excessHours, 0);
  const state = month ? monthState(month) : "empty";
  const monthLabel = month ? formatMonth(month.year, month.month, lang) : "";
  const monthInline = month ? formatMonth(month.year, month.month, lang, true) : "";
  const currency = tariff?.currency ?? "CRC";

  const close = async () => {
    if (!month) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.closeMonth({ year: month.year, month: month.month, coordinator_id: personaId });
      await onRefresh();
      setConfirmOpen(false);
      onToast(t("closure.toast.closed", { month: monthLabel }), {
        kind: "success",
        detail: t("closure.toast.closedDetail", {
          total: formatMoney(res.closure.total_payout, res.closure.currency, lang),
          file: res.closure.filename,
        }),
      });
    } catch (err) {
      setConfirmOpen(false);
      setError(describeError(err, t, "closure"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="closure">
      <Section className="closure-months" title={t("closure.monthsTitle")} description={t("closure.monthsDesc")}>
        <div role="radiogroup" aria-label={t("closure.monthsTitle")} className="month-list">
          {months.map((m) => {
            const st = monthState(m);
            return (
              <label key={m.key} className={`month-item ${m.key === selected ? "is-checked" : ""}`}>
                <input type="radio" name="month" className="sr-only" checked={m.key === selected} onChange={() => setSelected(m.key)} />
                <span className="month-name">{formatMonth(m.year, m.month, lang)}</span>
                {st === "closed" && (
                  <Badge tone="neutral" icon="lock">
                    {t("closure.state.closed")}
                  </Badge>
                )}
                {st === "ready" && <Badge tone="accent">{t("closure.state.ready")}</Badge>}
                {st === "blocked" && (
                  <Badge tone="warning" icon="alert">
                    {t("closure.state.blocked")}
                  </Badge>
                )}
                {st === "running" && <Badge tone="info">{t("closure.state.running")}</Badge>}
                {st === "empty" && <Badge tone="neutral">{t("closure.state.empty")}</Badge>}
              </label>
            );
          })}
        </div>

        <div className="tariff">
          <p className="eyebrow">{t("closure.tariffTitle")}</p>
          {tariff ? (
            <>
              <KeyValue
                items={[
                  { label: t("closure.rateA"), value: `${formatMoney(tariff.rate_cat_a, tariff.currency, lang)} / h` },
                  { label: t("closure.rateB"), value: `${formatMoney(tariff.rate_cat_b, tariff.currency, lang)} / h` },
                  { label: t("closure.surcharge"), value: `+${formatNumber(tariff.surcharge_percent, lang)} %` },
                  { label: t("closure.effective"), value: formatDateMedium(tariff.effective_from, lang) },
                ]}
              />
              <p className="field-hint">{t("closure.surchargeRule")}</p>
            </>
          ) : (
            <Callout tone="warning" title={t("closure.noTariff")} />
          )}
        </div>
      </Section>

      <div className="closure-main">
        {!month ? (
          <Section>
            <EmptyState icon="calendar" title={t("closure.noMonths")} />
          </Section>
        ) : closure ? (
          <ClosureResult closure={closure} data={data} onPreview={() => setCsvOpen(true)} />
        ) : (
          <Section
            title={t("closure.previewTitle", { month: monthLabel })}
            description={t("closure.previewDesc")}
            actions={<Badge tone="info">{t("closure.estimate")}</Badge>}
          >
            {state === "running" && (
              <Callout tone="info" title={t("closure.runningTitle")}>
                {t("closure.runningBody", { date: formatDateMedium(month.availableFrom, lang) })}
              </Callout>
            )}
            {state === "blocked" && (
              <Callout tone="warning" title={t("closure.blockedTitle", { n: month.openRecords.length })}>
                {t("closure.blockedBody")}{" "}
                {month.openRecords
                  .map((r) => `${cleanName(data.assistants.find((a) => a.assistant_id === r.assistant_id)?.full_name)} (${formatDateTime(r.check_in, lang)})`)
                  .join(", ")}
              </Callout>
            )}

            {preview.length === 0 ? (
              <EmptyState icon="history" title={t("closure.noAttendance")}>
                {t("closure.noAttendanceBody")}
              </EmptyState>
            ) : (
              <>
                <div className="table-wrap">
                  <table className="table table-stack">
                    <caption className="sr-only">{t("closure.previewTitle", { month: monthLabel })}</caption>
                    <thead>
                      <tr>
                        <th scope="col">{t("common.assistant")}</th>
                        <th scope="col" className="num">
                          {t("closure.col.worked")}
                        </th>
                        <th scope="col" className="num">
                          {t("closure.col.regular")}
                        </th>
                        <th scope="col" className="num">
                          {t("closure.col.surcharge")}
                        </th>
                        <th scope="col" className="num">
                          {t("closure.col.excess")}
                        </th>
                        <th scope="col" className="num">
                          {t("closure.col.estimated")}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.map((l) => (
                        <tr key={l.assistantId} className={l.excessHours > 0 ? "row-warning" : ""}>
                          <th scope="row" data-label={t("common.assistant")}>
                            <span className="cell-name">{cleanName(l.assistant?.full_name) || l.assistantId}</span>
                            <span className="muted small">{t("common.category", { cat: l.assistant?.category ?? "?" })}</span>
                          </th>
                          <td data-label={t("closure.col.worked")} className="num tabular">
                            {formatHours(l.workedHours, lang)}
                          </td>
                          <td data-label={t("closure.col.regular")} className="num tabular">
                            {formatHours(l.regularHours, lang)}
                          </td>
                          <td data-label={t("closure.col.surcharge")} className="num tabular">
                            {formatHours(l.surchargeHours, lang)}
                          </td>
                          <td data-label={t("closure.col.excess")} className="num tabular">
                            {l.excessHours > 0 ? (
                              <Badge tone="warning" icon="alert">
                                {formatHours(l.excessHours, lang)}
                              </Badge>
                            ) : (
                              "0 h"
                            )}
                          </td>
                          <td data-label={t("closure.col.estimated")} className="num tabular">
                            {formatMoney(l.estimatedPay, currency, lang)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr>
                        <th scope="row">{t("closure.total")}</th>
                        <td colSpan={3} />
                        <td className="num tabular">{formatHours(previewExcess, lang)}</td>
                        <td className="num tabular">
                          <strong>{formatMoney(previewTotal, currency, lang)}</strong>
                        </td>
                      </tr>
                    </tfoot>
                  </table>
                </div>
                {previewExcess > 0 && (
                  <Callout tone="warning" title={t("closure.excessTitle", { h: formatHours(previewExcess, lang) })}>
                    {t("closure.excessBody")}
                  </Callout>
                )}
              </>
            )}

            {error && (
              <Callout tone="danger" live="assertive" title={error.title}>
                {error.hint}
              </Callout>
            )}

            <div className="closure-cta">
              <p className="small muted">
                <Icon name="lock" size={14} /> {t("closure.irreversibleShort")}
              </p>
              <button
                type="button"
                className="btn btn-danger btn-lg"
                disabled={state !== "ready" || !tariff || busy}
                onClick={() => setConfirmOpen(true)}
              >
                <Icon name="lock" />
                {t("closure.closeBtn", { month: monthInline })}
              </button>
            </div>
          </Section>
        )}
      </div>

      {month && (
        <ConfirmDialog
          open={confirmOpen}
          tone="danger"
          icon="lock"
          title={t("closure.confirmTitle", { month: monthInline })}
          description={t("closure.confirmDesc")}
          confirmLabel={t("closure.confirmBtn")}
          acknowledge={t("closure.confirmAck")}
          busy={busy}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={() => void close()}
        >
          <ul className="confirm-list">
            <li>
              <Icon name="users" size={16} />
              {t("closure.confirm.assistants", { n: preview.length })}
            </li>
            <li>
              <Icon name="coins" size={16} />
              {t("closure.confirm.total", { total: formatMoney(previewTotal, currency, lang) })}
            </li>
            <li>
              <Icon name="file" size={16} />
              {t("closure.confirm.file")}
            </li>
            {previewExcess > 0 && (
              <li>
                <Icon name="alert" size={16} />
                {t("closure.confirm.excess", { h: formatHours(previewExcess, lang) })}
              </li>
            )}
          </ul>
        </ConfirmDialog>
      )}

      {closure && (
        <CsvPreviewDialog
          open={csvOpen}
          onClose={() => setCsvOpen(false)}
          filename={closure.filename}
          content={closure.csv_content}
          downloadUrl={apiClient.getPayrollExportUrl(closure.year, closure.month)}
        />
      )}
    </div>
  );
}

function ClosureResult({ closure, data, onPreview }: { closure: ClosureDTO; data: StateSnapshotResponse; onPreview: () => void }) {
  const { t, lang } = useLanguage();
  const closedBy = data.coordinators.find((c) => c.coordinator_id === closure.closed_by);
  const excessLines = closure.lines.filter((l) => l.unpaid_excess_hours > 0);
  return (
    <Section
      title={formatMonth(closure.year, closure.month, lang)}
      description={t("closure.closedMeta", {
        when: formatDateTime(closure.closed_at, lang),
        who: cleanName(closedBy?.full_name) || closure.closed_by,
        policy: closure.tariff_policy_id,
      })}
      actions={
        <Badge tone="neutral" icon="lock">
          {t("closure.immutable")}
        </Badge>
      }
    >
      <div className="stats stats-3">
        <Stat label={t("closure.totalPay")} value={formatMoney(closure.total_payout, closure.currency, lang)} icon="coins" />
        <Stat label={t("closure.assistants")} value={String(closure.lines.length)} icon="users" />
        <Stat
          label={t("closure.excessHours")}
          value={formatHours(closure.total_excess_hours, lang)}
          icon="alert"
          tone={closure.total_excess_hours > 0 ? "warning" : undefined}
          hint={closure.total_excess_hours > 0 ? t("closure.excessNotified") : t("closure.noExcess")}
        />
      </div>

      <div className="export-box">
        <span className="export-icon">
          <Icon name="file" size={20} />
        </span>
        <div className="export-text">
          <p className="export-name mono">{closure.filename}</p>
          <p className="small muted">{t("closure.exportRef", { ref: closure.export_reference })}</p>
        </div>
        <div className="btn-row">
          <button type="button" className="btn btn-secondary" onClick={onPreview}>
            <Icon name="eye" />
            {t("closure.viewCsv")}
          </button>
          <a className="btn btn-primary" href={apiClient.getPayrollExportUrl(closure.year, closure.month)} download={closure.filename}>
            <Icon name="download" />
            {t("closure.download")}
          </a>
        </div>
      </div>

      {excessLines.length > 0 && (
        <Callout tone="warning" title={t("closure.excessTitle", { h: formatHours(closure.total_excess_hours, lang) })}>
          {excessLines.map((l) => `${cleanName(l.assistant_name)}: ${formatHours(l.unpaid_excess_hours, lang)}`).join(" · ")}
          {". "}
          {t("closure.excessBody")}
        </Callout>
      )}

      <div className="table-wrap">
        <table className="table table-stack">
          <caption className="sr-only">{t("closure.linesCaption")}</caption>
          <thead>
            <tr>
              <th scope="col">{t("common.assistant")}</th>
              <th scope="col" className="num">
                {t("closure.col.regular")}
              </th>
              <th scope="col" className="num">
                {t("closure.col.surcharge")}
              </th>
              <th scope="col" className="num">
                {t("closure.col.rates")}
              </th>
              <th scope="col" className="num">
                {t("closure.col.excess")}
              </th>
              <th scope="col" className="num">
                {t("closure.col.total")}
              </th>
            </tr>
          </thead>
          <tbody>
            {closure.lines.map((l) => (
              <tr key={l.assistant_id} className={l.unpaid_excess_hours > 0 ? "row-warning" : ""}>
                <th scope="row" data-label={t("common.assistant")}>
                  <span className="cell-name">{cleanName(l.assistant_name)}</span>
                  <span className="muted small">{t("common.category", { cat: l.category })}</span>
                </th>
                <td data-label={t("closure.col.regular")} className="num tabular">
                  {formatHours(l.regular_hours, lang)}
                </td>
                <td data-label={t("closure.col.surcharge")} className="num tabular">
                  {formatHours(l.surcharge_hours, lang)}
                </td>
                <td data-label={t("closure.col.rates")} className="num tabular small">
                  {formatMoney(l.base_rate, l.currency, lang)} / {formatMoney(l.surcharge_rate, l.currency, lang)}
                </td>
                <td data-label={t("closure.col.excess")} className="num tabular">
                  {l.unpaid_excess_hours > 0 ? (
                    <Badge tone="warning" icon="alert">
                      {formatHours(l.unpaid_excess_hours, lang)}
                    </Badge>
                  ) : (
                    "0 h"
                  )}
                </td>
                <td data-label={t("closure.col.total")} className="num tabular">
                  <strong>{formatMoney(l.total_pay, l.currency, lang)}</strong>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="field-hint">
        <Icon name="info" size={14} /> {t("closure.immutableNote")}
      </p>
    </Section>
  );
}
