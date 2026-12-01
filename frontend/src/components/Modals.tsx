import { useRef, useState } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import type { TranslationKey } from "../i18n/translations";
import type { StateSnapshotResponse } from "../types/api";
import { getLabDisplayName } from "../utils/format";

interface LabRulesModalProps {
  open: boolean;
  onClose: () => void;
}

export function LabRulesModal({ open, onClose }: LabRulesModalProps) {
  const { t } = useLanguage();
  if (!open) return null;

  return (
    <div
      id="lab-rules-modal"
      className="cmd-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="lab-rules-title"
    >
      <div className="cmd-backdrop" onClick={onClose} />
      <div className="info-modal">
        <div className="info-modal-head">
          <h2 id="lab-rules-title">{t("rules.title")}</h2>
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={onClose}
            aria-label={t("rules.closeAria")}
          >
            {t("common.close")}
          </button>
        </div>
        <div className="info-modal-body">
          <ul className="rules-list">
            <li>
              <strong>{t("rules.item1Title")}</strong> {t("rules.item1Body")}
            </li>
            <li>
              <strong>{t("rules.item2Title")}</strong> {t("rules.item2Body")}
            </li>
            <li>
              <strong>{t("rules.item3Title")}</strong> {t("rules.item3Body")}
            </li>
            <li>
              <strong>{t("rules.item4Title")}</strong> {t("rules.item4Body")}
            </li>
          </ul>
        </div>
      </div>
    </div>
  );
}

interface MyBookingsModalProps {
  open: boolean;
  onClose: () => void;
  data: StateSnapshotResponse | null;
  studentId: string;
}

const BOOKING_STATUS_KEYS: Record<string, TranslationKey> = {
  ACTIVE: "bookings.status.ACTIVE",
  CHECKED_IN: "bookings.status.CHECKED_IN",
  COMPLETED: "bookings.status.COMPLETED",
  CANCELLED_BY_STUDENT: "bookings.status.CANCELLED_BY_STUDENT",
  CANCELLED_BY_SYSTEM: "bookings.status.CANCELLED_BY_SYSTEM",
  RELEASED_NO_SHOW: "bookings.status.RELEASED_NO_SHOW",
};

const BOOKING_STATUS_TONES: Record<string, string> = {
  ACTIVE: "is-info",
  CHECKED_IN: "is-live",
  COMPLETED: "is-done",
  CANCELLED_BY_STUDENT: "is-muted",
  CANCELLED_BY_SYSTEM: "is-warn",
  RELEASED_NO_SHOW: "is-warn",
};

const MODAL_MONTHS_ES = [
  "Ene", "Feb", "Mar", "Abr", "May", "Jun",
  "Jul", "Ago", "Sep", "Oct", "Nov", "Dic",
];
const MODAL_MONTHS_EN = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function formatBookingDate(iso: string, lang: "en" | "es"): string {
  const parts = iso.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return iso;
  const [, m, d] = parts;
  return lang === "es"
    ? `${d} ${MODAL_MONTHS_ES[m - 1] || m}`
    : `${MODAL_MONTHS_EN[m - 1] || m} ${d}`;
}

function formatBenchCode(code: string): string {
  const match = code.match(/(\d+)$/);
  return match ? match[1].padStart(2, "0") : code;
}

type BookingFilter = "all" | "active" | "past";

const BOOKING_FILTERS: readonly BookingFilter[] = ["all", "active", "past"];

export function MyBookingsModal({
  open,
  onClose,
  data,
  studentId,
}: MyBookingsModalProps) {
  const { lang, t } = useLanguage();
  const [filter, setFilter] = useState<BookingFilter>("all");
  const filterTabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  if (!open) return null;

  const handleFilterKeyDown = (
    e: React.KeyboardEvent<HTMLButtonElement>,
    index: number
  ) => {
    let nextIndex: number | null = null;
    if (e.key === "ArrowRight") {
      nextIndex = (index + 1) % BOOKING_FILTERS.length;
    } else if (e.key === "ArrowLeft") {
      nextIndex = (index - 1 + BOOKING_FILTERS.length) % BOOKING_FILTERS.length;
    } else if (e.key === "Home") {
      nextIndex = 0;
    } else if (e.key === "End") {
      nextIndex = BOOKING_FILTERS.length - 1;
    }
    if (nextIndex === null) return;
    e.preventDefault();
    setFilter(BOOKING_FILTERS[nextIndex]);
    filterTabRefs.current[nextIndex]?.focus();
  };

  const allList = (data?.reservations || [])
    .filter((r) => r.student_id === studentId)
    .slice()
    .reverse();

  const activeList = allList.filter(
    (r) => r.status === "ACTIVE" || r.status === "CHECKED_IN"
  );
  const pastList = allList.filter(
    (r) => r.status !== "ACTIVE" && r.status !== "CHECKED_IN"
  );

  const visibleList =
    filter === "active"
      ? activeList
      : filter === "past"
      ? pastList
      : allList;

  const machineMap = new Map(
    (data?.machines || []).map((m) => [m.machine_id, m])
  );
  const labMap = new Map((data?.labs || []).map((l) => [l.lab_id, l]));

  return (
    <div
      id="my-bookings-modal"
      className="cmd-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="my-bookings-title"
    >
      <div className="cmd-backdrop" onClick={onClose} />
      <div className="info-modal bookings-log-modal">
        <div className="info-modal-head">
          <div className="bookings-log-title-wrap">
            <h2 id="my-bookings-title">{t("bookings.title")}</h2>
            <span className="notif-count-pill mono">{allList.length}</span>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={onClose}
            aria-label={t("bookings.closeAria")}
          >
            {t("common.close")}
          </button>
        </div>

        {allList.length > 0 && (
          <div className="bookings-log-filters" role="tablist">
            <button
              ref={(el) => {
                filterTabRefs.current[0] = el;
              }}
              type="button"
              role="tab"
              aria-selected={filter === "all"}
              tabIndex={filter === "all" ? 0 : -1}
              className={`bookings-filter-pill ${filter === "all" ? "is-active" : ""}`}
              onKeyDown={(e) => handleFilterKeyDown(e, 0)}
              onClick={() => setFilter("all")}
            >
              {lang === "es" ? "Todas" : "All"} ({allList.length})
            </button>
            <button
              ref={(el) => {
                filterTabRefs.current[1] = el;
              }}
              type="button"
              role="tab"
              aria-selected={filter === "active"}
              tabIndex={filter === "active" ? 0 : -1}
              className={`bookings-filter-pill ${filter === "active" ? "is-active" : ""}`}
              onKeyDown={(e) => handleFilterKeyDown(e, 1)}
              onClick={() => setFilter("active")}
            >
              {lang === "es" ? "Activas" : "Active"} ({activeList.length})
            </button>
            <button
              ref={(el) => {
                filterTabRefs.current[2] = el;
              }}
              type="button"
              role="tab"
              aria-selected={filter === "past"}
              tabIndex={filter === "past" ? 0 : -1}
              className={`bookings-filter-pill ${filter === "past" ? "is-active" : ""}`}
              onKeyDown={(e) => handleFilterKeyDown(e, 2)}
              onClick={() => setFilter("past")}
            >
              {lang === "es" ? "Historial" : "History"} ({pastList.length})
            </button>
          </div>
        )}

        <div className="info-modal-body bookings-log-body" id="my-bookings-body">
          {!visibleList.length ? (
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
                  <rect x="3" y="4" width="18" height="17" rx="2" />
                  <path d="M8 2v4M16 2v4M3 10h18" />
                </svg>
              </span>
              <p>{t("bookings.empty")}</p>
            </div>
          ) : (
            <div className="booking-modal-list">
              {visibleList.map((r) => {
                const m = machineMap.get(r.machine_id);
                const l = labMap.get(r.lab_id);
                const statusKey = BOOKING_STATUS_KEYS[r.status];
                const tone = BOOKING_STATUS_TONES[r.status] || "is-muted";
                const benchNum = formatBenchCode(m ? m.code : r.machine_id);
                const benchLabel =
                  lang === "es" ? `Banco ${benchNum}` : `Bench ${benchNum}`;
                const durLabel = `${Number(r.duration_hours)} h`;
                return (
                  <article key={r.reservation_id} className="booking-log-row">
                    <span className={`booking-log-dot ${tone}`} aria-hidden="true" />
                    <div className="booking-log-main">
                      <div className="booking-log-top">
                        <strong>{benchLabel}</strong>
                        <span className="booking-log-lab">
                          {getLabDisplayName(r.lab_id, lang, l?.name)}
                        </span>
                      </div>
                      <div className="booking-log-meta">
                        <span>{formatBookingDate(r.day_date, lang)}</span>
                        <span>·</span>
                        <span className="mono">
                          {r.start_time}–{r.end_time}
                        </span>
                        <span>·</span>
                        <span>{durLabel}</span>
                        <span>·</span>
                        <span className="mono">{r.reservation_id}</span>
                      </div>
                    </div>
                    <span className={`booking-status-tag ${tone}`}>
                      {statusKey ? t(statusKey) : r.status}
                    </span>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
