import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import type { TranslationKey } from "../i18n/translations";
import type { AdvanceClockRequest, RoleId, StateSnapshotResponse } from "../types/api";
import { cleanName, formatDateLong, initials } from "../utils/format";
import { localizeNotification, notificationsFor } from "../utils/notifications";
import { Icon } from "./Icon";
import { ConfirmDialog } from "./Modals";

export const ROLE_LABEL: Record<RoleId, TranslationKey> = {
  student: "role.student",
  assistant: "role.assistant",
  coordinator: "role.coordinator",
  support: "role.support",
};

type PopoverId = "clock" | "notif" | "session" | null;

interface TopbarProps {
  data: StateSnapshotResponse | null;
  role: RoleId;
  personaId: string;
  personaName: string;
  personaMeta: string;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onAdvanceClock: (body: AdvanceClockRequest) => Promise<void>;
  onResetDemo: () => Promise<void>;
  onLogout: () => void;
}

function Popover({
  id,
  open,
  label,
  className,
  children,
}: {
  id: string;
  open: boolean;
  label: string;
  className?: string;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div id={id} className={`popover ${className ?? ""}`} role="dialog" aria-label={label}>
      {children}
    </div>
  );
}

export function Topbar({
  data,
  role,
  personaId,
  personaName,
  personaMeta,
  theme,
  onToggleTheme,
  onAdvanceClock,
  onResetDemo,
  onLogout,
}: TopbarProps) {
  const { lang, toggleLang, t } = useLanguage();
  const [open, setOpen] = useState<PopoverId>(null);
  const [resetOpen, setResetOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [seenCount, setSeenCount] = useState(0);
  const rootRef = useRef<HTMLElement | null>(null);
  const triggerRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!(e.target as HTMLElement).closest(".popover-anchor")) setOpen(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        const trigger = triggerRefs.current[open];
        setOpen(null);
        trigger?.focus();
      }
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const notifications = data ? notificationsFor(data, role, personaId) : [];
  const unread = Math.max(0, notifications.length - seenCount);
  useEffect(() => {
    if (open === "notif") setSeenCount(notifications.length);
  }, [open, notifications.length]);

  const toggle = (id: Exclude<PopoverId, null>) => setOpen((prev) => (prev === id ? null : id));

  const clockTime = data?.clock_time ?? "--:--";
  const clockDateLabel = data ? formatDateLong(data.clock_date, lang) : "";
  const clockShort = data
    ? new Intl.DateTimeFormat(lang === "es" ? "es-CR" : "en-US", {
        weekday: "short",
        day: "numeric",
        month: "short",
        timeZone: "UTC",
      })
        .format(new Date(`${data.clock_date}T00:00:00Z`))
        .replace(/\./g, "")
        .replace(/^./, (c) => c.toUpperCase())
    : "";

  const advance = async (body: AdvanceClockRequest) => {
    setBusy(true);
    try {
      await onAdvanceClock(body);
    } finally {
      setBusy(false);
    }
  };

  return (
    <header className="topbar" ref={rootRef}>
      <div className="topbar-inner">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            SG
          </span>
          <span className="brand-text">
            <span className="brand-name">SGLab</span>
            <span className="brand-sub">{t("app.tagline")}</span>
          </span>
        </div>

        <span className="role-chip">{t(ROLE_LABEL[role])}</span>

        <nav className="topbar-actions" aria-label={t("topbar.utilityNav")}>
          {/* System clock (the time every business rule uses) */}
          <div className="popover-anchor">
            <button
              ref={(el) => {
                triggerRefs.current.clock = el;
              }}
              type="button"
              className="topbar-btn clock-btn"
              aria-expanded={open === "clock"}
              aria-controls="popover-clock"
              aria-label={t("topbar.clockAria", { date: clockDateLabel, time: clockTime })}
              onClick={() => toggle("clock")}
            >
              <Icon name="clock" size={16} />
              <span className="clock-date">{clockShort}</span>
              <span className="clock-time tabular">{clockTime}</span>
            </button>
            <Popover id="popover-clock" open={open === "clock"} label={t("topbar.clockTitle")} className="popover-clock">
              <p className="popover-eyebrow">{t("topbar.clockTitle")}</p>
              <p className="popover-big tabular">{clockTime}</p>
              <p className="popover-text">
                {clockDateLabel}
                {data && ` · ${t("common.week", { week: data.clock_iso_week[1] })}`}
              </p>
              <p className="popover-note">{t("topbar.clockHelp")}</p>
              <div className="popover-divider" />
              <p className="popover-eyebrow">{t("topbar.demoTools")}</p>
              <div className="btn-row">
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => advance({ minutes: 15 })}>
                  +15 min
                </button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => advance({ hours: 1 })}>
                  +1 h
                </button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => advance({ days: 1 })}>
                  {t("topbar.plusDay")}
                </button>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm btn-block"
                onClick={() => {
                  setOpen(null);
                  setResetOpen(true);
                }}
              >
                <Icon name="refresh" size={14} />
                {t("topbar.resetDemo")}
              </button>
            </Popover>
          </div>

          <button
            type="button"
            className="topbar-btn lang-btn"
            onClick={toggleLang}
            aria-label={t("topbar.langAria")}
            lang={lang === "es" ? "en" : "es"}
          >
            <Icon name="globe" size={16} />
            <span aria-hidden="true">{lang === "es" ? "EN" : "ES"}</span>
          </button>

          <button
            type="button"
            className="topbar-btn icon-only"
            onClick={onToggleTheme}
            aria-label={theme === "dark" ? t("topbar.lightMode") : t("topbar.darkMode")}
            title={theme === "dark" ? t("topbar.lightMode") : t("topbar.darkMode")}
          >
            <Icon name={theme === "dark" ? "sun" : "moon"} size={16} />
          </button>

          <div className="popover-anchor">
            <button
              ref={(el) => {
                triggerRefs.current.notif = el;
              }}
              type="button"
              className="topbar-btn icon-only"
              aria-expanded={open === "notif"}
              aria-controls="popover-notif"
              aria-label={
                unread > 0 ? t("topbar.notificationsUnread", { count: unread }) : t("topbar.notifications")
              }
              onClick={() => toggle("notif")}
            >
              <Icon name="bell" size={16} />
              {unread > 0 && (
                <span className="notif-dot" aria-hidden="true">
                  {unread > 9 ? "9+" : unread}
                </span>
              )}
            </button>
            <Popover id="popover-notif" open={open === "notif"} label={t("topbar.notifications")} className="popover-notif">
              <div className="popover-head">
                <p className="popover-title">{t("topbar.notifications")}</p>
                <span className="muted small">{t("topbar.notifScope")}</span>
              </div>
              {notifications.length === 0 ? (
                <div className="notif-empty">
                  <Icon name="bell" size={18} />
                  <p>{t("topbar.noNotifications")}</p>
                </div>
              ) : (
                <ul className="notif-list">
                  {notifications.slice(0, 20).map((n) => {
                    const item = data ? localizeNotification(n, data, lang, t) : null;
                    if (!item) return null;
                    return (
                      <li key={item.id} className={`notif notif-${item.tone}`}>
                        <span className="notif-mark" aria-hidden="true" />
                        <div>
                          <p className="notif-title">{item.title}</p>
                          <p className="notif-body">{item.body}</p>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Popover>
          </div>

          <div className="popover-anchor">
            <button
              ref={(el) => {
                triggerRefs.current.session = el;
              }}
              type="button"
              className="topbar-btn session-btn"
              aria-expanded={open === "session"}
              aria-controls="popover-session"
              aria-label={t("topbar.sessionAria", { name: cleanName(personaName) })}
              onClick={() => toggle("session")}
            >
              <span className="avatar" aria-hidden="true">
                {initials(personaName)}
              </span>
              <span className="session-name">{cleanName(personaName)}</span>
              <Icon name="chevronDown" size={14} className="session-chevron" />
            </button>
            <Popover id="popover-session" open={open === "session"} label={t("topbar.session")} className="popover-session">
              <div className="session-card">
                <span className="avatar avatar-lg" aria-hidden="true">
                  {initials(personaName)}
                </span>
                <div>
                  <p className="popover-title">{cleanName(personaName)}</p>
                  <p className="muted small">{t(ROLE_LABEL[role])}</p>
                  <p className="muted small mono">{personaMeta}</p>
                </div>
              </div>
              <div className="popover-divider" />
              <button type="button" className="btn btn-secondary btn-block" onClick={onLogout}>
                <Icon name="logout" size={16} />
                {t("topbar.signOut")}
              </button>
            </Popover>
          </div>
        </nav>
      </div>

      <ConfirmDialog
        open={resetOpen}
        tone="warning"
        icon="refresh"
        title={t("topbar.resetTitle")}
        description={t("topbar.resetBody")}
        confirmLabel={t("topbar.resetConfirm")}
        busy={busy}
        onCancel={() => setResetOpen(false)}
        onConfirm={async () => {
          setBusy(true);
          try {
            await onResetDemo();
          } finally {
            setBusy(false);
            setResetOpen(false);
          }
        }}
      />
    </header>
  );
}
