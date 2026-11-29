import { useEffect, useRef, useState } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import type { RoleId, StateSnapshotResponse } from "../types/api";
import {
  getInitials,
  getLabDisplayName,
  getPersonasForRole,
  ROLES,
} from "../utils/format";

type OpenPopover = "notif" | "session" | null;

interface TopbarProps {
  data: StateSnapshotResponse | null;
  activeRole: RoleId;
  selectedPersonaId: string;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onOpenMyBookings: () => void;
  onOpenLabRules: () => void;
  onLogout: () => void;
}

function getNotificationTone(subject: string): "success" | "warn" | "info" {
  const s = subject.toLowerCase();
  if (s.includes("confirmed") || s.includes("closed")) return "success";
  if (s.includes("no-show") || s.includes("excess") || s.includes("released")) {
    return "warn";
  }
  return "info";
}

function localizeNotificationSubject(subject: string, lang: "en" | "es"): string {
  if (lang !== "es") return subject;
  if (subject === "Machine Reservation Confirmed") {
    return "Reserva de estación confirmada";
  }
  if (subject === "Reservation Released (No-Show)") {
    return "Reserva liberada (inasistencia)";
  }
  if (subject === "New Shift Assigned") {
    return "Nuevo turno asignado";
  }
  if (subject.startsWith("Unpaid Excess Hours Detected")) {
    return subject.replace(
      "Unpaid Excess Hours Detected",
      "Horas excedentes sin pago"
    );
  }
  if (subject.startsWith("Monthly Payroll Closed")) {
    return subject.replace("Monthly Payroll Closed", "Planilla mensual cerrada");
  }
  return subject;
}

const NOTIF_MONTHS_ES = [
  "Ene", "Feb", "Mar", "Abr", "May", "Jun",
  "Jul", "Ago", "Sep", "Oct", "Nov", "Dic",
];
const NOTIF_MONTHS_EN = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function formatNotifDate(isoDate: string, lang: "en" | "es"): string {
  const parts = isoDate.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return isoDate;
  const [, m, d] = parts;
  if (lang === "es") {
    return `${d} ${NOTIF_MONTHS_ES[m - 1] || m}`;
  }
  return `${NOTIF_MONTHS_EN[m - 1] || m} ${d}`;
}

function resolveLabLabel(
  labId: string,
  data: StateSnapshotResponse | null,
  lang: "en" | "es"
): string {
  const lab = data?.labs?.find((l) => l.lab_id === labId);
  return getLabDisplayName(labId, lang, lab?.name);
}

function resolveRecipientLabel(
  recipientId: string,
  data: StateSnapshotResponse | null
): string {
  const student = data?.students?.find((s) => s.student_id === recipientId);
  if (student) return student.full_name;
  const assistant = data?.assistants?.find((a) => a.assistant_id === recipientId);
  if (assistant) return assistant.full_name;
  const coord = data?.coordinators?.find((c) => c.coordinator_id === recipientId);
  if (coord) return coord.full_name;
  return recipientId;
}

function formatBenchNumber(machineCode: string): string {
  const match = machineCode.match(/(\d+)$/);
  return match ? match[1].padStart(2, "0") : machineCode;
}

function formatNotificationBody(
  body: string,
  lang: "en" | "es",
  data: StateSnapshotResponse | null
): string {
  // 1. Reservation confirmed:
  // "Reservation RES-107 confirmed for machine C2-PC12 in lab LAB-C2 on 2026-12-10 08:00:00-10:00:00."
  const resConfirmed = body.match(
    /^Reservation\s+(\S+)\s+confirmed for machine\s+(\S+)\s+in lab\s+(\S+)\s+on\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})(?::\d{2})?-(\d{2}:\d{2})(?::\d{2})?\.?$/
  );
  if (resConfirmed) {
    const [, , machineCode, labId, isoDate, start, end] = resConfirmed;
    const bench = formatBenchNumber(machineCode);
    const labName = resolveLabLabel(labId, data, lang);
    const dateLabel = formatNotifDate(isoDate, lang);
    return lang === "es"
      ? `Banco ${bench} en ${labName} · ${dateLabel}, ${start}–${end}`
      : `Bench ${bench} in ${labName} · ${dateLabel}, ${start}–${end}`;
  }

  // 2. Reservation released (no-show):
  // "Reservation RES-101 was released after exceeding..."
  const resReleased = body.match(/^Reservation\s+(\S+)\s+was released/i);
  if (resReleased) {
    const [, resId] = resReleased;
    return lang === "es"
      ? `Reserva ${resId} liberada (15 min sin check-in).`
      : `Reservation ${resId} released (15-min no-show).`;
  }

  // 3. New shift assigned:
  // "Assigned shift SH-112 in lab LAB-C1 on 2026-11-01 08:00:00-12:00:00..."
  const shiftAssigned = body.match(
    /^Assigned shift\s+(\S+)\s+in lab\s+(\S+)\s+on\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})(?::\d{2})?-(\d{2}:\d{2})(?::\d{2})?/
  );
  if (shiftAssigned) {
    const [, , labId, isoDate, start, end] = shiftAssigned;
    const labName = resolveLabLabel(labId, data, lang);
    const dateLabel = formatNotifDate(isoDate, lang);
    return lang === "es"
      ? `${labName} · ${dateLabel}, ${start}–${end}`
      : `${labName} · ${dateLabel}, ${start}–${end}`;
  }

  // 4. Unpaid excess hours:
  const excessMatch = body.match(/Total unpaid excess hours:\s*([\d.]+)h/i);
  if (excessMatch) {
    const [, hrs] = excessMatch;
    return lang === "es"
      ? `${hrs} h excedentes sin pago sobre el tope semanal.`
      : `${hrs} h unpaid excess above weekly cap.`;
  }

  // 5. Monthly payroll closed:
  const payrollMatch = body.match(
    /^Closed\s+(\d{4}-\d{2})\s+with\s+(\d+)\s+assistant\(s\)/i
  );
  if (payrollMatch) {
    const [, period, count] = payrollMatch;
    return lang === "es"
      ? `Período ${period} cerrado · ${count} asistente(s).`
      : `Period ${period} closed · ${count} assistant(s).`;
  }

  return body.replace(/(\d{2}:\d{2}):00-(\d{2}:\d{2}):00/g, "$1–$2");
}

export function Topbar({
  data,
  activeRole,
  selectedPersonaId,
  theme,
  onToggleTheme,
  onOpenMyBookings,
  onOpenLabRules,
  onLogout,
}: TopbarProps) {
  const { lang, toggleLang, t } = useLanguage();
  const [openPopover, setOpenPopover] = useState<OpenPopover>(null);
  const [liveNow, setLiveNow] = useState<Date>(() => new Date());
  const topbarRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => {
      setLiveNow(new Date());
    }, 15000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const handleDocClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && !target.closest(".popover-anchor")) {
        setOpenPopover(null);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpenPopover(null);
      }
    };
    document.addEventListener("click", handleDocClick);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("click", handleDocClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const personas = getPersonasForRole(data, activeRole, t, lang);
  const activePersona =
    personas.find((p) => p.id === selectedPersonaId) || personas[0] || null;
  const avatarText = activePersona ? getInitials(activePersona.name) : "--";
  const activeRoleOption = ROLES.find((r) => r.id === activeRole);
  const displayName = activePersona
    ? activePersona.name.replace(/\s*\([^)]*\)/g, "").trim()
    : activeRoleOption
    ? t(activeRoleOption.labelKey)
    : t("topbar.sessionFallback");

  const notifCount = data?.notifications.length ?? 0;
  const weekdayShort = liveNow.toLocaleDateString(lang === "es" ? "es-CR" : "en-US", {
    weekday: "short",
  });
  const weekdayFormatted =
    weekdayShort.charAt(0).toUpperCase() + weekdayShort.slice(1).replace(/\.$/, "");
  const timeFormatted = liveNow.toLocaleTimeString(lang === "es" ? "es-CR" : "en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  const clockLabel = `${weekdayFormatted} ${timeFormatted}`;
  const clockTitle = liveNow.toLocaleDateString(lang === "es" ? "es-CR" : "en-US", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  });

  const toggle = (which: Exclude<OpenPopover, null>) => {
    setOpenPopover((prev) => (prev === which ? null : which));
  };

  return (
    <header className="topbar header-shell" ref={topbarRef}>
      <div className="topbar-inner">
        <div className="topbar-left">
          <div className="topbar-brand">
            <span className="brand-wordmark">{t("topbar.brand")}</span>
          </div>
          <span className="topbar-sep" aria-hidden="true" />
          <div className="topbar-nav-group">
            {activeRole === "student" && (
              <button
                type="button"
                className="topbar-nav-link"
                id="btn-my-bookings"
                onClick={onOpenMyBookings}
              >
                {t("topbar.myBookings")}
              </button>
            )}
            <button
              type="button"
              className="topbar-nav-link"
              id="btn-lab-rules"
              onClick={onOpenLabRules}
            >
              {t("topbar.labRules")}
            </button>
          </div>
        </div>

        <nav className="topbar-actions" aria-label={t("topbar.utilityNav")}>
          {/* Live Real-Time Clock */}
          <div
            className="topbar-btn clock-pill mono"
            id="btn-clock-popover"
            title={clockTitle}
            aria-label={clockTitle}
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="10" />
              <polyline points="12 6 12 12 16 14" />
            </svg>
            <span id="topbar-clock-label">{clockLabel}</span>
          </div>

          <span className="topbar-sep" aria-hidden="true" />

          <button
            type="button"
            className="topbar-btn topbar-ghost lang-toggle mono"
            id="btn-lang-toggle"
            aria-label={t("topbar.langToggleAria")}
            title={t("topbar.langToggleTitle")}
            onClick={toggleLang}
          >
            <span className={lang === "en" ? "lang-active" : "lang-inactive"}>
              EN
            </span>
            <span className="lang-sep" aria-hidden="true">
              /
            </span>
            <span className={lang === "es" ? "lang-active" : "lang-inactive"}>
              ES
            </span>
          </button>

          <button
            type="button"
            className="topbar-icon-btn topbar-ghost"
            id="btn-theme-toggle"
            aria-label={
              theme === "dark"
                ? t("topbar.switchToLight")
                : t("topbar.switchToDark")
            }
            onClick={onToggleTheme}
          >
            <svg
              className="icon-sun"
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
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2" />
              <path d="M12 20v2" />
              <path d="m4.93 4.93 1.41 1.41" />
              <path d="m17.66 17.66 1.41 1.41" />
              <path d="M2 12h2" />
              <path d="M20 12h2" />
              <path d="m6.34 17.66-1.41 1.41" />
              <path d="m19.07 4.93-1.41 1.41" />
            </svg>
            <svg
              className="icon-moon"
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
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
          </button>

          {/* Notifications Drawer */}
          <div className="popover-anchor">
            <button
              type="button"
              className="topbar-icon-btn topbar-ghost"
              id="btn-notif-toggle"
              aria-haspopup="dialog"
              aria-expanded={openPopover === "notif"}
              aria-controls="notif-drawer"
              aria-label={t("topbar.notifications")}
              onClick={(e) => {
                e.stopPropagation();
                toggle("notif");
              }}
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
                <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                <path d="M13.73 21a2 2 0 0 1-3.46 0" />
              </svg>
              {notifCount > 0 && (
                <span className="notif-badge" id="notif-count">
                  {notifCount}
                </span>
              )}
            </button>

            {openPopover === "notif" && (
              <div
                className="popover-panel popover-drawer notif-popover"
                id="notif-drawer"
                role="dialog"
                aria-label={t("topbar.systemNotifications")}
              >
                <div className="popover-header notif-popover-header">
                  <span className="popover-title">
                    {t("topbar.notifications")}
                  </span>
                  <span className="notif-count-pill mono" id="notif-drawer-count">
                    {notifCount}
                  </span>
                </div>
                <div className="notif-list" id="notif-list">
                  {notifCount === 0 ? (
                    <div className="notif-empty">
                      <span className="notif-empty-icon" aria-hidden="true">
                        <svg
                          width="20"
                          height="20"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.8"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
                        </svg>
                      </span>
                      <p>{t("topbar.noNotifications")}</p>
                    </div>
                  ) : (
                    [...(data?.notifications || [])].reverse().map((n) => {
                      const tone = getNotificationTone(n.subject);
                      return (
                        <article key={n.index} className="notif-entry">
                          <span
                            className={`notif-icon is-${tone}`}
                            aria-hidden="true"
                          >
                            {tone === "success" ? (
                              <svg
                                width="14"
                                height="14"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.4"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              >
                                <polyline points="20 6 9 17 4 12" />
                              </svg>
                            ) : tone === "warn" ? (
                              <svg
                                width="14"
                                height="14"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.2"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              >
                                <circle cx="12" cy="12" r="10" />
                                <line x1="12" y1="8" x2="12" y2="12" />
                                <line x1="12" y1="16" x2="12.01" y2="16" />
                              </svg>
                            ) : (
                              <svg
                                width="14"
                                height="14"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.1"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              >
                                <rect
                                  x="3"
                                  y="4"
                                  width="18"
                                  height="18"
                                  rx="2"
                                  ry="2"
                                />
                                <line x1="16" y1="2" x2="16" y2="6" />
                                <line x1="8" y1="2" x2="8" y2="6" />
                                <line x1="3" y1="10" x2="21" y2="10" />
                              </svg>
                            )}
                          </span>
                          <div className="notif-entry-content">
                            <div className="notif-entry-head">
                              <span className="notif-entry-title">
                                {localizeNotificationSubject(n.subject, lang)}
                              </span>
                              <span className="notif-entry-meta">
                                {resolveRecipientLabel(n.recipient_id, data)}
                              </span>
                            </div>
                            <p className="notif-entry-body">
                              {formatNotificationBody(n.body, lang, data)}
                            </p>
                          </div>
                        </article>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          <span className="topbar-sep" aria-hidden="true" />

          {/* Session & Role Switcher */}
          <div className="popover-anchor">
            <button
              type="button"
              className="topbar-btn session-chip"
              id="btn-session-popover"
              aria-haspopup="dialog"
              aria-expanded={openPopover === "session"}
              aria-controls="session-popover"
              aria-label={t("topbar.sessionAria")}
              onClick={(e) => {
                e.stopPropagation();
                toggle("session");
              }}
            >
              <span
                className="session-avatar mono"
                id="session-avatar"
                aria-hidden="true"
              >
                {avatarText}
              </span>
              <span className="session-name" id="session-name">
                {displayName}
              </span>
              <svg
                className="session-chevron"
                width="14"
                height="14"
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

            {openPopover === "session" && (
              <div
                className="popover-panel session-popover"
                id="session-popover"
                role="dialog"
                aria-label={t("topbar.sessionAria")}
              >
                <div className="popover-header">
                  <div>
                    <div className="popover-title">{displayName}</div>
                    <div className="popover-meta mono">
                      {activePersona?.meta
                        ? `${activePersona.meta}${activeRoleOption ? ` · ${t(activeRoleOption.labelKey)}` : ""}`
                        : activeRoleOption
                          ? t(activeRoleOption.labelKey)
                          : ""}
                    </div>
                  </div>
                </div>

                <div className="popover-section">
                  <button
                    type="button"
                    id="btn-sign-out"
                    className="session-option session-signout"
                    onClick={() => {
                      setOpenPopover(null);
                      onLogout();
                    }}
                  >
                    <span className="session-option-main">
                      <span className="session-option-name">
                        {t("topbar.signOut")}
                      </span>
                    </span>
                    <span className="session-option-check" aria-hidden="true">
                      <svg
                        width="14"
                        height="14"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                        <polyline points="16 17 21 12 16 7" />
                        <line x1="21" y1="12" x2="9" y2="12" />
                      </svg>
                    </span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </nav>
      </div>
    </header>
  );
}
