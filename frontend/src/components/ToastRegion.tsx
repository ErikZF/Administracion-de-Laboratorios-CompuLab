import { useCallback, useEffect, useRef, useState } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import { Icon, type IconName } from "./Icon";

export type ToastKind = "info" | "success" | "warning" | "error";

export interface ToastOptions {
  kind?: ToastKind;
  /** Secondary line under the message. */
  detail?: string;
  undoLabel?: string;
  onUndo?: () => Promise<void> | void;
  durationMs?: number;
}

export interface ToastItem {
  id: number;
  message: string;
  detail?: string;
  kind: ToastKind;
  undoLabel?: string;
  onUndo?: () => Promise<void> | void;
  durationMs: number;
}

export type ShowToast = (message: string, options?: ToastOptions) => void;

let nextToastId = 1;

export function useToasts() {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback<ShowToast>((message, options = {}) => {
    const { kind = "info", detail, undoLabel, onUndo } = options;
    // Toasts with an action stay longer (WCAG 2.2.1); errors stay longest.
    const durationMs = options.durationMs ?? (onUndo ? 10000 : kind === "error" ? 9000 : 5000);
    const id = nextToastId++;
    setToasts((prev) => [
      ...prev.filter((item) => !(item.message === message && item.kind === kind)).slice(-3),
      { id, message, detail, kind, undoLabel, onUndo, durationMs },
    ]);
  }, []);

  return { toasts, showToast, dismissToast };
}

const ICONS: Record<ToastKind, IconName> = {
  info: "info",
  success: "checkCircle",
  warning: "alert",
  error: "xCircle",
};

function Toast({
  toast,
  onDismiss,
  onUndoError,
}: {
  toast: ToastItem;
  onDismiss: (id: number) => void;
  onUndoError: (message: string) => void;
}) {
  const { t } = useLanguage();
  const [paused, setPaused] = useState(false);
  const remaining = useRef(toast.durationMs);
  const startedAt = useRef(Date.now());

  useEffect(() => {
    if (paused) return;
    startedAt.current = Date.now();
    const id = window.setTimeout(() => onDismiss(toast.id), remaining.current);
    return () => {
      window.clearTimeout(id);
      remaining.current -= Date.now() - startedAt.current;
    };
  }, [paused, onDismiss, toast.id]);

  return (
    <div
      className={`toast toast-${toast.kind}`}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <Icon name={ICONS[toast.kind]} size={18} className="toast-icon" />
      <div className="toast-body">
        <p className="toast-msg">{toast.message}</p>
        {toast.detail && <p className="toast-detail">{toast.detail}</p>}
      </div>
      {toast.onUndo && (
        <button
          type="button"
          className="toast-action"
          onClick={async () => {
            const undo = toast.onUndo;
            onDismiss(toast.id);
            try {
              await undo?.();
            } catch (err) {
              onUndoError(err instanceof Error ? err.message : t("toast.undoError"));
            }
          }}
        >
          <Icon name="undo" size={14} />
          {toast.undoLabel || t("common.undo")}
        </button>
      )}
      <button type="button" className="icon-btn icon-btn-sm" aria-label={t("toast.dismiss")} onClick={() => onDismiss(toast.id)}>
        <Icon name="x" size={14} />
      </button>
    </div>
  );
}

interface ToastRegionProps {
  toasts: ToastItem[];
  onDismiss: (id: number) => void;
  onUndoError: (message: string) => void;
}

/** Two persistent live regions: polite for status, assertive for errors. */
export function ToastRegion({ toasts, onDismiss, onUndoError }: ToastRegionProps) {
  const { t } = useLanguage();
  const polite = toasts.filter((x) => x.kind !== "error");
  const assertive = toasts.filter((x) => x.kind === "error");
  return (
    <div className="toast-stack" aria-label={t("toast.region")} role="region">
      <div role="status" aria-live="polite" aria-relevant="additions" className="toast-list">
        {polite.map((toast) => (
          <Toast key={toast.id} toast={toast} onDismiss={onDismiss} onUndoError={onUndoError} />
        ))}
      </div>
      <div role="alert" aria-live="assertive" aria-relevant="additions" className="toast-list">
        {assertive.map((toast) => (
          <Toast key={toast.id} toast={toast} onDismiss={onDismiss} onUndoError={onUndoError} />
        ))}
      </div>
    </div>
  );
}
