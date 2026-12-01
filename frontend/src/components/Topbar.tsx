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

function getNotificationTone(
  subject: string
): "success" | "warn" | "danger" | "info" {
  const s = subject.toLowerCase();
  if (
    s.includes("cancelada") ||
    s.includes("cancelled") ||
    s.includes("fuera de servicio") ||
    s.includes("turno no cubierto") ||
    s.includes("sin asistente") ||
    s.includes("uncovered")
  ) {
    return "danger";
  }
  if (
    s.includes("liberada") ||
    s.includes("no presentarse") ||
    s.includes("no-show") ||
    s.includes("sobre el tope") ||
    s.includes("excess") ||
    s.includes("released")
  ) {
    return "warn";
  }
  if (
    s.includes("confirmada") ||
    s.includes("confirmed") ||
    s.includes("mes cerrado") ||
    s.includes("closed")
  ) {
    return "success";
  }
  return "info";
}

function localizeNotificationSubject(subject: string, lang: "en" | "es"): string {
  if (lang === "en") {
    if (subject === "Nuevo turno asignado") return "New Shift Assigned";
    if (subject === "Reserva confirmada") return "Reservation Confirmed";
    if (subject === "Reserva liberada por no presentarse") {
      return "Reservation Released (No-Show)";
    }
    if (subject === "Reserva cancelada: equipo fuera de servicio") {
      return "Reservation Cancelled: Machine Out of Service";
    }
    if (subject === "Reserva cancelada: turno sin asistente") {
      return "Reservation Cancelled: Uncovered Shift";
    }
    if (subject.startsWith("Turno no cubierto:")) {
      return subject.replace("Turno no cubierto:", "Uncovered Shift:");
    }
    if (subject.startsWith("Horas sobre el tope sin pagar")) {
      return subject.replace(
        "Horas sobre el tope sin pagar",
        "Unpaid Excess Hours"
      );
    }
    if (subject.startsWith("Mes cerrado")) {
      return subject.replace("Mes cerrado", "Month Closed");
    }
    return subject;
  }

  // Spanish localization for any legacy English subjects
  if (subject === "Machine Reservation Confirmed") {
    return "Reserva confirmada";
  }
  if (subject === "Reservation Released (No-Show)") {
    return "Reserva liberada por no presentarse";
  }
  if (subject === "New Shift Assigned") {
    return "Nuevo turno asignado";
  }
  if (subject.startsWith("Unpaid Excess Hours Detected")) {
    return subject.replace(
      "Unpaid Excess Hours Detected",
      "Horas sobre el tope sin pagar"
    );
  }
  if (subject.startsWith("Monthly Payroll Closed")) {
    return subject.replace("Monthly Payroll Closed", "Mes cerrado");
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
  // Spanish backend bodies -> translate cleanly when lang === "en"
  if (lang === "en") {
    const esShift = body.match(
      /^Se le asignó el turno\s+(\S+)\s+en\s+(.+?)\s+el\s+(.+?)\.?$/
    );
    if (esShift) {
      const [, shiftId, labName, slotDesc] = esShift;
      return `Assigned shift ${shiftId} in ${labName} on ${slotDesc}.`;
    }

    const esResConfirmed = body.match(
      /^Su reserva\s+(\S+)\s+quedó confirmada:\s*equipo\s+(\S+)\s+en\s+(.+?),\s*el\s+(.+?)\.?$/
    );
    if (esResConfirmed) {
      const [, resId, machineCode, labName, slotDesc] = esResConfirmed;
      return `Reservation ${resId} confirmed: station ${machineCode} in ${labName}, on ${slotDesc}.`;
    }

    const esNoShow = body.match(
      /^Se liberó su reserva\s+(\S+)\s+del\s+(.+?),\s*porque no se registró la llegada en los primeros\s+(\d+)\s+minutos\.?$/
    );
    if (esNoShow) {
      const [, resId, slotDesc, mins] = esNoShow;
      return `Reservation ${resId} (${slotDesc}) was released because check-in was not recorded within ${mins} minutes.`;
    }

    const esUncovered = body.match(
      /^Nadie marcó entrada en el turno\s+(\S+)\s+de\s+(.+?)\s+en\s+(.+?)\s+del\s+(.+?),\s*así que quedó como no cubierto\.?$/
    );
    if (esUncovered) {
      const [, shiftId, who, labName, slotDesc] = esUncovered;
      return `No check-in recorded for shift ${shiftId} (${who}) in ${labName} on ${slotDesc}; marked as uncovered.`;
    }

    const esCancelNoAsst = body.match(
      /^Se canceló su reserva\s+(\S+)\s+en\s+(.+?)\s+del\s+(.+?),\s*porque el turno del asistente no se cubrió/
    );
    if (esCancelNoAsst) {
      const [, resId, labName, slotDesc] = esCancelNoAsst;
      return `Reservation ${resId} in ${labName} (${slotDesc}) was cancelled because the assistant shift was uncovered.`;
    }

    const esCancelOos = body.match(
      /^Se canceló su reserva\s+(\S+)\s+en el equipo\s+(\S+)\s+de\s+(.+?)\s+del\s+(.+?),\s*porque el equipo quedó fuera de servicio/
    );
    if (esCancelOos) {
      const [, resId, machineCode, labName, slotDesc] = esCancelOos;
      return `Reservation ${resId} on station ${machineCode} in ${labName} (${slotDesc}) was cancelled because the station went out of service.`;
    }

    const esExcess = body.match(
      /^Hay\s+([\d.]+)\s*h trabajadas por encima del tope semanal que no se pagarán\.\s*Detalle:\s*(.+?)\.?$/
    );
    if (esExcess) {
      const [, hrs, details] = esExcess;
      return `${hrs} h worked above the weekly cap will not be paid. Details: ${details}.`;
    }

    const esClosed = body.match(
      /^Se cerró el mes\s+(\d{4}-\d{2})\s+con\s+(\d+)\s+asistente\(s\)\.\s*Total a pagar:\s*([\d.]+)\s+(\S+);\s*horas sobre el tope sin pagar:\s*([\d.]+)\s*h\./
    );
    if (esClosed) {
      const [, period, count, total, currency, excess] = esClosed;
      return `Closed ${period} with ${count} assistant(s). Total payout: ${total} ${currency}; unpaid excess: ${excess} h.`;
    }
  }

  // Legacy English bodies
  // 1. Reservation confirmed:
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
  const resReleased = body.match(/^Reservation\s+(\S+)\s+was released/i);
  if (resReleased) {
    const [, resId] = resReleased;
    return lang === "es"
      ? `Reserva ${resId} liberada (15 min sin check-in).`
      : `Reservation ${resId} released (15-min no-show).`;
  }

  // 3. New shift assigned:
  const shiftAssigned = body.match(
    /^Assigned shift\s+(\S+)\s+in lab\s+(\S+)\s+on\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})(?::\d{2})?-(\d{2}:\d{2})(?::\d{2})?/
  );
  if (shiftAssigned) {
    const [, , labId, isoDate, start, end] = shiftAssigned;
    const labName = resolveLabLabel(labId, data, lang);
    const dateLabel = formatNotifDate(isoDate, lang);
    return `${labName} · ${dateLabel}, ${start}–${end}`;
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

  const userNotifications = (data?.notifications || []).filter(
    (n) => n.recipient_id === selectedPersonaId
  );
  const notifCount = userNotifications.length;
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
                    [...userNotifications].reverse().map((n) => {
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
                            ) : tone === "danger" ? (
                              <svg
                                width="14"
                                height="14"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.3"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              >
                                <circle cx="12" cy="12" r="10" />
                                <line x1="15" y1="9" x2="9" y2="15" />
                                <line x1="9" y1="9" x2="15" y2="15" />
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
