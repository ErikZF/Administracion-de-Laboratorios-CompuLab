import { useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { ToastOptions } from "../components/ToastRegion";
import { useLanguage } from "../i18n/LanguageContext";
import type { TranslateFn } from "../i18n/translations";
import type { ClosureDTO, StateSnapshotResponse } from "../types/api";
import {
  formatCRC,
  getLabCampusLabel,
  getLabDisplayName,
} from "../utils/format";

interface ParsedPeriod {
  year: number;
  month: number;
  period: string;
}

function parsePeriod(value: string): ParsedPeriod | null {
  const match = /^(\d{4})-(\d{2})$/.exec(String(value || "").trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  if (
    !Number.isInteger(year) ||
    !Number.isInteger(month) ||
    month < 1 ||
    month > 12 ||
    year < 2000
  ) {
    return null;
  }
  return {
    year,
    month,
    period: `${String(year).padStart(4, "0")}-${String(month).padStart(
      2,
      "0"
    )}`,
  };
}

function getFirstDayOfNextMonth(year: number, month: number): string {
  const nextYear = month === 12 ? year + 1 : year;
  const nextMonth = month === 12 ? 1 : month + 1;
  return `${String(nextYear).padStart(4, "0")}-${String(nextMonth).padStart(
    2,
    "0"
  )}-01`;
}

interface ClosureValidation {
  valid: boolean;
  canClose: boolean;
  kind: "error" | "neutral" | "ok";
  parsed: ParsedPeriod | null;
  existingClosure: ClosureDTO | null;
  message: string;
}

function validateClosureInputs(
  state: StateSnapshotResponse,
  coordinatorId: string,
  periodValue: string,
  t: TranslateFn
): ClosureValidation {
  const parsed = parsePeriod(periodValue);
  if (!parsed) {
    return {
      valid: false,
      canClose: false,
      kind: "error",
      parsed: null,
      existingClosure: null,
      message: t("sup.val.invalidPeriod"),
    };
  }

  const coordinators = state.coordinators || [];
  const coordinator = coordinators.find(
    (c) => c.coordinator_id === coordinatorId
  );
  if (!coordinator) {
    return {
      valid: false,
      canClose: false,
      kind: "error",
      parsed,
      existingClosure: null,
      message: t("sup.val.invalidCoord"),
    };
  }
  if (coordinator.role !== "SUPPORT_COORDINATOR") {
    return {
      valid: false,
      canClose: false,
      kind: "error",
      parsed,
      existingClosure: null,
      message: t("sup.val.onlySupport"),
    };
  }

  const closures = state.closures || [];
  const existingClosure =
    closures.find((c) => c.period === parsed.period) || null;
  if (existingClosure) {
    return {
      valid: false,
      canClose: false,
      kind: "neutral",
      parsed,
      existingClosure,
      message: t("sup.val.alreadyClosed"),
    };
  }

  const firstDayNext = getFirstDayOfNextMonth(parsed.year, parsed.month);
  if (state.clock_date < firstDayNext) {
    return {
      valid: false,
      canClose: false,
      kind: "neutral",
      parsed,
      existingClosure: null,
      message: t("sup.val.inProgress", { date: firstDayNext }),
    };
  }

  if (!state.tariff_policy) {
    return {
      valid: false,
      canClose: false,
      kind: "error",
      parsed,
      existingClosure: null,
      message: t("sup.val.noTariff"),
    };
  }

  return {
    valid: true,
    canClose: true,
    kind: "ok",
    parsed,
    existingClosure: null,
    message: "",
  };
}

function getPreviousMonthPeriod(clockDate: string): string {
  const match = /^(\d{4})-(\d{2})-\d{2}$/.exec(String(clockDate || "").trim());
  if (!match) return "2026-10";
  let year = Number(match[1]);
  let month = Number(match[2]) - 1;
  if (month === 0) {
    month = 12;
    year -= 1;
  }
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}`;
}

interface SupportViewProps {
  data: StateSnapshotResponse;
  selectedPersonaId: string;
  onRefresh: () => Promise<void>;
  onToast: (message: string, options?: ToastOptions) => void;
}

export function SupportView({
  data,
  selectedPersonaId,
  onRefresh,
  onToast,
}: SupportViewProps) {
  const { lang, t } = useLanguage();
  const [activeTab, setActiveTab] = useState<"ops" | "payroll">("ops");
  const [selectedPeriod, setSelectedPeriod] = useState(() =>
    getPreviousMonthPeriod(data.clock_date)
  );
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submittedInvalid, setSubmittedInvalid] = useState(false);

  const labs = data.labs || [];
  const closures = data.closures || [];
  const metrics = data.metrics;
  const tariff = data.tariff_policy || null;

  const coordinators = useMemo(
    () =>
      [...(data.coordinators || [])].sort((a, b) => {
        if (a.role === b.role)
          return a.coordinator_id.localeCompare(b.coordinator_id);
        return a.role === "SUPPORT_COORDINATOR" ? -1 : 1;
      }),
    [data.coordinators]
  );

  const selectedCoordinatorId = useMemo(() => {
    if (coordinators.some((c) => c.coordinator_id === selectedPersonaId)) {
      return selectedPersonaId;
    }
    const cSup = coordinators.find((c) => c.coordinator_id === "C-SUP");
    if (cSup) return cSup.coordinator_id;
    const sup = coordinators.find((c) => c.role === "SUPPORT_COORDINATOR");
    return sup ? sup.coordinator_id : coordinators[0]?.coordinator_id || "";
  }, [coordinators, selectedPersonaId]);

  const activeCoordinator =
    coordinators.find((c) => c.coordinator_id === selectedCoordinatorId) ||
    null;

  const validation = useMemo(
    () => validateClosureInputs(data, selectedCoordinatorId, selectedPeriod, t),
    [data, selectedCoordinatorId, selectedPeriod, t]
  );

  const targetClosure: ClosureDTO | null =
    validation.existingClosure ||
    (closures.length > 0 ? closures[closures.length - 1] : null);

  const totalLabs = metrics?.total_labs ?? labs.length;
  const openLabs =
    metrics?.open_labs_now ?? labs.filter((l) => l.is_open_now).length;
  const totalMachines = metrics?.total_machines ?? 0;
  const inServiceMachines = metrics?.in_service_machines ?? 0;
  const oosMachines = metrics?.out_of_service_machines ?? 0;
  const weeklyResHours = Number(metrics?.weekly_reservation_hours || 0);
  const weeklyShiftHours = Number(metrics?.weekly_shift_hours || 0);
  const [isoYear, isoWeek] = data.clock_iso_week || [0, 0];
  const isoWeekLabel = `${t("topbar.weekLabel")} ${isoYear}-W${String(
    isoWeek
  ).padStart(2, "0")}`;

  const handleCloseMonth = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;

    if (!validation.canClose || !validation.parsed) {
      setSubmittedInvalid(true);
      return;
    }

    setIsSubmitting(true);
    try {
      const response = await apiClient.closeMonth({
        year: validation.parsed.year,
        month: validation.parsed.month,
        coordinator_id: selectedCoordinatorId,
      });
      setIsSubmitting(false);
      await onRefresh();
      const totalStr = response?.closure
        ? ` · ${formatCRC(response.closure.total_payout)}`
        : "";
      onToast(
        t("sup.toast.closed", {
          period: validation.parsed.period,
          total: totalStr,
        }),
        { kind: "success" }
      );
    } catch (err) {
      setIsSubmitting(false);
      onToast(
        err instanceof Error ? err.message : t("sup.toast.closeError"),
        { kind: "error" }
      );
    }
  };

  const isEs = lang === "es";
  const opsTabLabel = isEs ? "Laboratorios" : "Labs";
  const payrollTabLabel = isEs ? "Cierre mensual" : "Monthly Close";
  const payrollSub = isEs
    ? "Planilla y exportación CSV."
    : "Payroll and CSV export.";

  const tabs = [
    {
      id: "ops" as const,
      label: opsTabLabel,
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
      id: "payroll" as const,
      label: payrollTabLabel,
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
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="8" y1="13" x2="16" y2="13" />
          <line x1="8" y1="17" x2="13" y2="17" />
        </svg>
      ),
    },
  ];

  const renderClosureDetail = (closure: ClosureDTO | null) => {
    if (!closure) {
      return (
        <section id="support-closure-detail" className="ops-section">
          <div className="ops-section-head">
            <div className="ops-section-title-group">
              <h3 className="ops-section-title">
                {t("sup.closureDetailTitle")}
              </h3>
            </div>
          </div>
          <div className="ops-empty">{t("sup.kpi.noClosures")}</div>
        </section>
      );
    }
    const lines = closure.lines || [];
    const totalRegular = lines.reduce(
      (acc, l) => acc + Number(l.regular_hours || 0),
      0
    );
    const totalSurcharge = lines.reduce(
      (acc, l) => acc + Number(l.surcharge_hours || 0),
      0
    );

    return (
      <section id="support-closure-detail" className="ops-section">
        <div className="ops-section-head">
          <div className="ops-section-title-group">
            <h3 className="ops-section-title">{t("sup.closureDetailTitle")}</h3>
            <p className="ops-section-desc">
              {t("sup.closureDetailDesc", {
                period: closure.period,
                closedAt: closure.closed_at,
                closedBy: closure.closed_by,
              })}
            </p>
          </div>
          <span className="ops-tag">{closure.export_reference}</span>
        </div>

        <div className="ops-table-wrap">
          <table className="ops-table">
            <thead>
              <tr>
                <th>{t("common.assistant")}</th>
                <th>{t("sup.table.category")}</th>
                <th className="is-num">{t("sup.table.regularHours")}</th>
                <th className="is-num">{t("sup.table.surchargeHours")}</th>
                <th className="is-num">{t("sup.table.unpaidExcess")}</th>
                <th className="is-num">{t("sup.table.total")}</th>
              </tr>
            </thead>
            <tbody>
              {lines.length === 0 ? (
                <tr>
                  <td colSpan={6} className="ops-empty">
                    {t("sup.noAttendancePeriod")}
                  </td>
                </tr>
              ) : (
                lines.map((line) => (
                  <tr key={line.assistant_id}>
                    <td>
                      <div className="ops-cell-primary">
                        {line.assistant_name}
                      </div>
                      <div className="ops-cell-sub">{line.assistant_id}</div>
                    </td>
                    <td>
                      <span className="ops-tag">Cat. {line.category}</span>
                    </td>
                    <td className="is-num">
                      {Number(line.regular_hours || 0).toFixed(2)} h
                    </td>
                    <td className="is-num">
                      {Number(line.surcharge_hours || 0).toFixed(2)} h
                    </td>
                    <td className="is-num">
                      {Number(line.unpaid_excess_hours || 0).toFixed(2)} h
                    </td>
                    <td className="is-num ops-cell-primary">
                      {formatCRC(line.total_pay)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={2}>{t("sup.consolidatedTotals")}</td>
                <td className="is-num">{totalRegular.toFixed(2)} h</td>
                <td className="is-num">{totalSurcharge.toFixed(2)} h</td>
                <td className="is-num">
                  {Number(closure.total_excess_hours || 0).toFixed(2)} h
                </td>
                <td className="is-num">{formatCRC(closure.total_payout)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      </section>
    );
  };

  const renderExportArea = (closure: ClosureDTO | null) => {
    if (!closure) return null;
    const exportUrl = apiClient.getPayrollExportUrl(
      closure.year,
      closure.month
    );
    const csvContent =
      typeof closure.csv_content === "string" && closure.csv_content.length > 0
        ? closure.csv_content
        : t("sup.csvUnavailable");

    return (
      <div id="support-export-area" className="ops-band">
        <div className="ops-band-head">
          <span className="ops-band-label">{t("sup.exportFor")}</span>
          <span className="ops-tag is-accent">{closure.period}</span>
        </div>

        <a
          className="btn-cta-secondary"
          style={{
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            gap: "0.45rem",
            width: "100%",
            textDecoration: "none",
          }}
          href={exportUrl}
          download={closure.filename}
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
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="7 10 12 15 17 10" />
            <line x1="12" y1="15" x2="12" y2="3" />
          </svg>
          <span>{t("sup.downloadCsv")}</span>
        </a>

        <details className="ops-disclosure-inline">
          <summary>{t("sup.previewCsv")}</summary>
          <div className="ops-hint" style={{ marginTop: "0.35rem" }}>
            {closure.filename} · Ref {closure.export_reference}
          </div>
          <pre className="ops-csv-pre">{csvContent}</pre>
        </details>
      </div>
    );
  };

  return (
    <div className="fluent-shell">
      <div className="split-workspace">
        <section className="workspace-left">
          <div className="inline-stepper-bar">
            <ol className="stepper stepper-icons" aria-label={t("sup.title")}>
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
              <header className="ops-header">
                <h1 className="apple-heading" style={{ margin: 0 }}>
                  <span className="apple-heading-strong" id="support-labs-heading">
                    {opsTabLabel}
                  </span>
                  <span className="apple-heading-muted">
                    {isoWeekLabel} · {data.clock_date}
                  </span>
                </h1>
                <button
                  type="button"
                  className="btn-cta-primary"
                  style={{ height: "38px", padding: "0 1rem" }}
                  onClick={() => setActiveTab("payroll")}
                >
                  <span>{payrollTabLabel} →</span>
                </button>
              </header>

              {/* Borderless 4-Column Hairline KPI Strip */}
              <div className="ops-metric-bar">
                <div className="ops-metric-cell">
                  <span className="ops-metric-label">
                    {t("sup.kpi.openLabs")}
                  </span>
                  <span className="ops-metric-val">
                    {openLabs} / {totalLabs}
                  </span>
                  <span className="ops-metric-sub">
                    {openLabs === totalLabs
                      ? t("sup.kpi.allOperating")
                      : t("sup.kpi.noActiveShift", {
                          count: totalLabs - openLabs,
                        })}
                  </span>
                </div>

                <div className="ops-metric-cell">
                  <span className="ops-metric-label">
                    {t("sup.kpi.oosMachines")}
                  </span>
                  <span className="ops-metric-val">
                    <span>{oosMachines}</span>
                    {oosMachines > 0 && (
                      <span
                        className="ops-status-sq"
                        style={{ background: "#F59E0B" }}
                        aria-hidden="true"
                      />
                    )}
                  </span>
                  <span className="ops-metric-sub">
                    {t("sup.kpi.inServiceOf", {
                      inService: inServiceMachines,
                      total: totalMachines,
                    })}
                  </span>
                </div>

                <div className="ops-metric-cell">
                  <span className="ops-metric-label">
                    {t("sup.kpi.reservedHours")}
                  </span>
                  <span className="ops-metric-val">
                    {weeklyResHours.toFixed(1)} h
                  </span>
                  <span className="ops-metric-sub">
                    {t("sup.kpi.scheduledShiftHours", {
                      hours: weeklyShiftHours.toFixed(1),
                    })}
                  </span>
                </div>

                <div className="ops-metric-cell">
                  <span className="ops-metric-label">
                    {t("sup.kpi.closedMonths")}
                  </span>
                  <span className="ops-metric-val">{closures.length}</span>
                  <span className="ops-metric-sub">
                    {closures.length > 0
                      ? t("sup.kpi.lastClosure", {
                          period: closures[closures.length - 1].period,
                        })
                      : t("sup.kpi.noClosures")}
                  </span>
                </div>
              </div>

              {/* Clean Full-Width Lab Table (Zero Duplicate Headings) */}
              <section
                className="ops-section"
                aria-labelledby="support-labs-heading"
              >
                <div className="ops-table-wrap">
                  <table className="ops-table">
                    <thead>
                      <tr>
                        <th>{t("sup.table.lab")}</th>
                        <th>{t("sup.table.status")}</th>
                        <th className="is-num">{t("sup.table.stations")}</th>
                        <th className="is-num">{t("sup.table.weeklyUsage")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {labs.map((lab) => {
                        const oos = Number(lab.out_of_service_count || 0);
                        const pct = Number(lab.weekly_occupancy_percent || 0);
                        return (
                          <tr key={lab.lab_id}>
                            <td>
                              <div className="ops-cell-primary">
                                {getLabDisplayName(lab.lab_id, lang, lab.name)}
                              </div>
                              <div className="ops-cell-sub">
                                {getLabCampusLabel(lab.lab_id, lang, lab.campus)}
                              </div>
                            </td>
                            <td>
                              <span
                                className={`ops-status ${
                                  lab.is_open_now ? "is-open" : "is-muted"
                                }`}
                              >
                                <span
                                  className="ops-status-sq"
                                  aria-hidden="true"
                                />
                                <span>
                                  {lab.is_open_now
                                    ? t("common.open")
                                    : t("common.closed")}
                                </span>
                              </span>
                            </td>
                            <td className="is-num">
                              <div className="ops-cell-primary">
                                {lab.in_service_count} / {lab.total_machines}
                              </div>
                              {oos > 0 ? (
                                <div className="ops-cell-sub">
                                  <span
                                    className="ops-status is-warn"
                                    style={{ fontSize: "11.5px" }}
                                  >
                                    <span
                                      className="ops-status-sq"
                                      aria-hidden="true"
                                    />
                                    <span>
                                      {t("sup.oosInline", { count: oos })}
                                    </span>
                                  </span>
                                </div>
                              ) : (
                                <div className="ops-cell-sub">
                                  {t("sup.allInService")}
                                </div>
                              )}
                            </td>
                            <td className="is-num">
                              <div className="ops-occ-cell">
                                <div className="ops-cell-primary">
                                  {pct.toFixed(1)}%
                                </div>
                                <div
                                  className="ops-occ-bar"
                                  aria-hidden="true"
                                >
                                  <div
                                    className="ops-occ-fill"
                                    style={{
                                      width: `${Math.min(
                                        100,
                                        Math.max(0, pct)
                                      )}%`,
                                    }}
                                  />
                                </div>
                                <div className="ops-cell-sub">
                                  {Number(
                                    lab.weekly_reserved_hours || 0
                                  ).toFixed(1)}
                                  h /{" "}
                                  {Number(lab.weekly_shift_hours || 0).toFixed(
                                    1
                                  )}
                                  h
                                </div>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}

          {activeTab === "payroll" && (
            <div className="step-panel step1-vertical">
              <div className="step1-stack">
                <div className="apple-heading">
                  <span
                    className="apple-heading-strong"
                    id="support-close-heading"
                  >
                    {payrollTabLabel}
                  </span>
                  <span className="apple-heading-muted">{payrollSub}</span>
                </div>

                {/* Compact Tariff Info Card (Matches Student Step 3) */}
                {tariff ? (
                  <div
                    className="apple-info-card"
                    style={{
                      display: "flex",
                      flexDirection: "column",
                      gap: "0.65rem",
                    }}
                  >
                    <div className="ops-band-head">
                      <span className="ops-band-label">
                        {t("sup.tariffTitle")}
                      </span>
                      <span className="ops-tag">{tariff.policy_id}</span>
                    </div>
                    <div
                      className="ops-kv-grid"
                      style={{
                        gridTemplateColumns: "repeat(4, minmax(0, 1fr))",
                      }}
                    >
                      <div>
                        <div className="ops-kv-key">Cat. A</div>
                        <div className="ops-kv-val">
                          {formatCRC(tariff.rate_cat_a)}/h
                        </div>
                      </div>
                      <div>
                        <div className="ops-kv-key">Cat. B</div>
                        <div className="ops-kv-val">
                          {formatCRC(tariff.rate_cat_b)}/h
                        </div>
                      </div>
                      <div>
                        <div className="ops-kv-key">
                          {isEs ? "Recargo" : "Surcharge"}
                        </div>
                        <div className="ops-kv-val">
                          +{Number(tariff.surcharge_percent || 0).toFixed(0)}%
                        </div>
                      </div>
                      <div>
                        <div className="ops-kv-key">
                          {t("sup.tariffEffective")}
                        </div>
                        <div className="ops-kv-val">
                          {tariff.effective_from}
                        </div>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="ops-callout is-error">
                    {t("sup.noTariff")}
                  </div>
                )}

                {/* Clean Closure Form */}
                <form
                  id="support-close-form"
                  className="ops-form"
                  style={{ gap: "1.15rem" }}
                  noValidate
                  onSubmit={(e) => void handleCloseMonth(e)}
                >
                  <div className="ops-field-row">
                    <div className="ops-field">
                      <label
                        htmlFor="support-period-input"
                        className="field-label"
                      >
                        {t("sup.accountingPeriod")}
                      </label>
                      <input
                        type="month"
                        id="support-period-input"
                        className="ops-input"
                        value={selectedPeriod}
                        onChange={(e) => {
                          setSubmittedInvalid(false);
                          setSelectedPeriod(e.target.value);
                        }}
                        required
                      />
                    </div>

                    <div className="ops-field">
                      <span className="field-label">{t("sup.responsible")}</span>
                      <div
                        className="ops-input"
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          opacity: 0.85,
                        }}
                      >
                        {activeCoordinator ? (
                          <>
                            <span>{activeCoordinator.full_name}</span>
                            <span className="ops-tag">
                              {activeCoordinator.coordinator_id}
                            </span>
                          </>
                        ) : (
                          <span className="ops-hint">
                            {t("sup.noCoordAssigned")}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {!validation.canClose && (
                    <div
                      id="support-validation"
                      className={`ops-callout ${
                        validation.kind === "error" || submittedInvalid
                          ? "is-error"
                          : "is-warn"
                      }`}
                      role="status"
                      aria-live="polite"
                    >
                      {validation.message}
                    </div>
                  )}

                  <div className="step-panel-footer step-footer-between">
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => setActiveTab("ops")}
                    >
                      ← {opsTabLabel}
                    </button>
                    <button
                      type="submit"
                      id="btn-close-month"
                      className="btn-cta-primary"
                      disabled={!validation.canClose || isSubmitting}
                    >
                      <span>
                        {isSubmitting ? t("sup.closingBtn") : t("sup.closeBtn")}
                      </span>
                    </button>
                  </div>
                </form>

                {/* Payroll Closure Detail & CSV Export (shown cleanly below when closed) */}
                {targetClosure && (
                  <>
                    {renderClosureDetail(targetClosure)}
                    {renderExportArea(targetClosure)}
                  </>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
