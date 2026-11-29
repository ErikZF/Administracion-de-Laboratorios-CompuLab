import { useCallback, useState } from "react";
import { useLanguage } from "../i18n/LanguageContext";

export type ToastKind = "info" | "success" | "warning" | "error";

export interface ToastOptions {
  kind?: ToastKind;
  undoLabel?: string;
  onUndo?: () => Promise<void> | void;
  durationMs?: number;
}

export interface ToastItem {
  id: number;
  message: string;
  kind: ToastKind;
  undoLabel?: string;
  onUndo?: () => Promise<void> | void;
}

let nextToastId = 1;

export function useToasts() {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback(
    (message: string, options: ToastOptions = {}) => {
      const {
        kind = "info",
        undoLabel,
        onUndo,
        durationMs = 4500,
      } = options;
      const text = String(message ?? "");
      const id = nextToastId++;
      setToasts((prev) => [
        ...prev.filter((item) => !(item.message === text && item.kind === kind)),
        { id, message: text, kind, undoLabel, onUndo },
      ]);
      if (durationMs > 0) {
        window.setTimeout(() => {
          dismissToast(id);
        }, durationMs);
      }
    },
    [dismissToast]
  );

  return { toasts, showToast, dismissToast };
}

interface ToastRegionProps {
  toasts: ToastItem[];
  onDismiss: (id: number) => void;
  onUndoError: (message: string) => void;
}

export function ToastRegion({ toasts, onDismiss, onUndoError }: ToastRegionProps) {
  const { t } = useLanguage();
  return (
    <div
      id="toast-region"
      className="toast-region"
      aria-live="polite"
      aria-atomic="false"
    >
      {toasts.map((toast) => {
        const dotClass =
          toast.kind === "success"
            ? "is-open"
            : toast.kind === "warning"
            ? "is-warn"
            : toast.kind === "error"
            ? "is-danger"
            : "";

        return (
          <div
            key={toast.id}
            className="toast"
            role={toast.kind === "error" ? "alert" : "status"}
          >
            <span
              className={`status-dot ${dotClass}`.trim()}
              aria-hidden="true"
            />
            <span className="toast-msg">{toast.message}</span>
            {toast.onUndo && (
              <button
                type="button"
                className="toast-undo"
                onClick={async () => {
                  const undoFn = toast.onUndo;
                  onDismiss(toast.id);
                  if (undoFn) {
                    try {
                      await undoFn();
                    } catch (err) {
                      onUndoError(
                        err instanceof Error
                          ? err.message
                          : t("toast.undoError")
                      );
                    }
                  }
                }}
              >
                {toast.undoLabel || t("common.undo")}
              </button>
            )}
            <button
              type="button"
              className="toast-close"
              aria-label={t("toast.dismiss")}
              onClick={() => onDismiss(toast.id)}
            >
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              >
                <line x1="18" y1="6" x2="6" y2="18" />
                <line x1="6" y1="6" x2="18" y2="18" />
              </svg>
            </button>
          </div>
        );
      })}
    </div>
  );
}
