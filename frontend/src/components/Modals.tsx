import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import { Icon, type IconName } from "./Icon";

/**
 * Accessible modal built on the native <dialog> element: showModal() gives
 * focus containment, inert background and Escape-to-close for free, and the
 * browser returns focus to the opener when it closes.
 */
export function Dialog({
  open,
  onClose,
  title,
  description,
  icon,
  tone = "neutral",
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  icon?: IconName;
  tone?: "neutral" | "danger" | "warning";
  children?: ReactNode;
  footer?: ReactNode;
  size?: "md" | "lg";
}) {
  const { t } = useLanguage();
  const ref = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={`dialog dialog-${size} dialog-${tone}`}
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      {open && (
        <div className="dialog-inner">
          <div className="dialog-head">
            {icon && (
              <span className={`dialog-icon dialog-icon-${tone}`}>
                <Icon name={icon} size={20} />
              </span>
            )}
            <div className="dialog-head-text">
              <h2 id={titleId} className="dialog-title">
                {title}
              </h2>
              {description && (
                <p id={descId} className="dialog-desc">
                  {description}
                </p>
              )}
            </div>
            <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")}>
              <Icon name="x" size={18} />
            </button>
          </div>
          {children && <div className="dialog-body">{children}</div>}
          {footer && <div className="dialog-foot">{footer}</div>}
        </div>
      )}
    </dialog>
  );
}

/**
 * Confirmation for consequential actions. When `acknowledge` is given the
 * user must tick it first (used for irreversible operations).
 */
export function ConfirmDialog({
  open,
  title,
  description,
  children,
  confirmLabel,
  tone = "danger",
  icon = "alert",
  acknowledge,
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  confirmLabel: string;
  tone?: "danger" | "warning";
  icon?: IconName;
  acknowledge?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [ack, setAck] = useState(false);
  const ackId = useId();
  useEffect(() => {
    if (!open) setAck(false);
  }, [open]);
  const blocked = Boolean(acknowledge) && !ack;
  return (
    <Dialog
      open={open}
      onClose={busy ? () => undefined : onCancel}
      title={title}
      description={description}
      icon={icon}
      tone={tone}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={busy}>
            {t("common.cancel")}
          </button>
          <button
            type="button"
            className={`btn ${tone === "danger" ? "btn-danger" : "btn-primary"}`}
            onClick={onConfirm}
            disabled={blocked || busy}
            aria-busy={busy}
          >
            {busy ? t("common.working") : confirmLabel}
          </button>
        </>
      }
    >
      {children}
      {acknowledge && (
        <label className="ack" htmlFor={ackId}>
          <input id={ackId} type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          <span>{acknowledge}</span>
        </label>
      )}
    </Dialog>
  );
}

export function CsvPreviewDialog({
  open,
  onClose,
  filename,
  content,
  downloadUrl,
}: {
  open: boolean;
  onClose: () => void;
  filename: string;
  content: string | null;
  downloadUrl: string;
}) {
  const { t } = useLanguage();
  const rows = (content ?? "").trim().split(/\r?\n/).filter(Boolean).map((line) => line.split(","));
  const [head, ...body] = rows;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={filename}
      description={t("closure.csvDialogDesc")}
      icon="file"
      size="lg"
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            {t("common.close")}
          </button>
          <a className="btn btn-primary" href={downloadUrl} download={filename}>
            <Icon name="download" />
            {t("closure.download")}
          </a>
        </>
      }
    >
      {head ? (
        <div className="table-wrap">
          <table className="table table-compact mono">
            <thead>
              <tr>
                {head.map((h) => (
                  <th key={h} scope="col">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((r, i) => (
                <tr key={i}>
                  {r.map((c, j) => (
                    <td key={j}>{c}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">{t("closure.csvUnavailable")}</p>
      )}
    </Dialog>
  );
}
