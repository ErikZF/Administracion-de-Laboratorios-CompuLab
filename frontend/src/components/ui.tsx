import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

export type Tone = "neutral" | "success" | "warning" | "danger" | "info" | "accent" | "surcharge";

/* ---------------------------------------------------------------- Badge -- */

export function Badge({
  tone = "neutral",
  icon,
  children,
  title,
}: {
  tone?: Tone;
  icon?: IconName;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={`badge badge-${tone}`} title={title}>
      {icon && <Icon name={icon} size={12} strokeWidth={2.4} />}
      {children}
    </span>
  );
}

/** Status text preceded by a shaped marker (never colour alone). */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`status status-${tone}`}>
      <span className="status-mark" aria-hidden="true" />
      {children}
    </span>
  );
}

/* ---------------------------------------------------------- PageHeader -- */

export function PageHeader({
  title,
  subtitle,
  aside,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <header className="page-header">
      <div className="page-header-text">
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {aside && <div className="page-header-aside">{aside}</div>}
    </header>
  );
}

/* -------------------------------------------------------------- Section -- */

export function Section({
  title,
  description,
  actions,
  children,
  className,
  step,
  id,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  step?: number;
  id?: string;
}) {
  const headingId = useId();
  return (
    <section className={`card ${className ?? ""}`.trim()} aria-labelledby={title ? headingId : undefined} id={id}>
      {(title || actions) && (
        <div className="card-head">
          <div className="card-head-text">
            {title && (
              <h2 className="card-title" id={headingId}>
                {step !== undefined && (
                  <span className="step-num" aria-hidden="true">
                    {step}
                  </span>
                )}
                {title}
              </h2>
            )}
            {description && <p className="card-desc">{description}</p>}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/* --------------------------------------------------------------- Callout -- */

export function Callout({
  tone = "info",
  title,
  children,
  icon,
  action,
  live,
}: {
  tone?: Exclude<Tone, "neutral" | "accent" | "surcharge">;
  title?: ReactNode;
  children?: ReactNode;
  icon?: IconName;
  action?: ReactNode;
  /** "assertive" renders role=alert (errors); "polite" renders role=status. */
  live?: "assertive" | "polite";
}) {
  const defaultIcon: IconName =
    tone === "danger" ? "xCircle" : tone === "warning" ? "alert" : tone === "success" ? "checkCircle" : "info";
  return (
    <div
      className={`callout callout-${tone}`}
      role={live === "assertive" ? "alert" : live === "polite" ? "status" : undefined}
    >
      <Icon name={icon ?? defaultIcon} size={18} className="callout-icon" />
      <div className="callout-body">
        {title && <p className="callout-title">{title}</p>}
        {children && <div className="callout-text">{children}</div>}
      </div>
      {action && <div className="callout-action">{action}</div>}
    </div>
  );
}

/* ----------------------------------------------------------- EmptyState -- */

export function EmptyState({
  icon = "info",
  title,
  children,
  action,
}: {
  icon?: IconName;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Icon name={icon} size={20} />
      </span>
      <p className="empty-title">{title}</p>
      {children && <p className="empty-text">{children}</p>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  );
}

/* ----------------------------------------------------------------- Meter -- */

/**
 * Horizontal usage meter: committed value + optional projected increment,
 * with overflow highlighted. Exposed as role="meter" with a text alternative.
 */
export function Meter({
  value,
  max,
  projected = 0,
  label,
  valueText,
  size = "md",
}: {
  value: number;
  max: number;
  projected?: number;
  label: string;
  valueText: string;
  size?: "sm" | "md";
}) {
  const safeMax = max > 0 ? max : 1;
  const total = value + projected;
  const over = total > max;
  const scale = Math.max(safeMax, total);
  const usedPct = Math.min(100, (value / scale) * 100);
  const projPct = Math.min(100 - usedPct, (projected / scale) * 100);
  const capPct = (safeMax / scale) * 100;
  return (
    <div
      className={`meter meter-${size} ${over ? "is-over" : ""}`}
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={Math.min(total, max)}
      aria-valuetext={valueText}
    >
      <span className="meter-used" style={{ width: `${usedPct}%` }} />
      {projected > 0 && <span className="meter-proj" style={{ left: `${usedPct}%`, width: `${projPct}%` }} />}
      {over && <span className="meter-cap" style={{ left: `${capPct}%` }} />}
    </div>
  );
}

/* ------------------------------------------------------------------ Tabs -- */

export interface TabItem<T extends string> {
  id: T;
  label: ReactNode;
  icon?: IconName;
  count?: number;
}

export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  idPrefix,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (id: T) => void;
  label: string;
  idPrefix: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next = -1;
    if (e.key === "ArrowRight") next = (index + 1) % items.length;
    else if (e.key === "ArrowLeft") next = (index - 1 + items.length) % items.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = items.length - 1;
    if (next >= 0) {
      e.preventDefault();
      onChange(items[next].id);
      refs.current[next]?.focus();
    }
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {items.map((item, index) => {
        const selected = item.id === value;
        return (
          <button
            key={item.id}
            ref={(el) => {
              refs.current[index] = el;
            }}
            type="button"
            role="tab"
            id={`${idPrefix}-tab-${item.id}`}
            aria-selected={selected}
            aria-controls={`${idPrefix}-panel-${item.id}`}
            tabIndex={selected ? 0 : -1}
            className={`tab ${selected ? "is-selected" : ""}`}
            onClick={() => onChange(item.id)}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            {item.icon && <Icon name={item.icon} size={16} />}
            <span>{item.label}</span>
            {item.count !== undefined && <span className="tab-count">{item.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({
  idPrefix,
  id,
  children,
}: {
  idPrefix: string;
  id: string;
  children: ReactNode;
}) {
  return (
    <div
      role="tabpanel"
      id={`${idPrefix}-panel-${id}`}
      aria-labelledby={`${idPrefix}-tab-${id}`}
      className="tabpanel"
      tabIndex={0}
    >
      {children}
    </div>
  );
}

/* ------------------------------------------------------------- Checklist -- */

export interface CheckItem {
  id: string;
  state: "ok" | "fail" | "warn" | "info" | "pending";
  label: ReactNode;
  detail?: ReactNode;
}

const CHECK_ICON: Record<CheckItem["state"], IconName> = {
  ok: "check",
  fail: "x",
  warn: "alert",
  info: "info",
  pending: "clock",
};

export function Checklist({ items, label }: { items: CheckItem[]; label: string }) {
  return (
    <ul className="checklist" aria-label={label}>
      {items.map((item) => (
        <li key={item.id} className={`check check-${item.state}`}>
          <span className="check-icon">
            <Icon name={CHECK_ICON[item.state]} size={14} strokeWidth={2.6} />
          </span>
          <span className="check-text">
            <span className="check-label">{item.label}</span>
            {item.detail && <span className="check-detail">{item.detail}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

/* --------------------------------------------------------------- Rules -- */

export function RuleStrip({ label, rules }: { label: string; rules: { icon: IconName; text: ReactNode }[] }) {
  return (
    <ul className="rules" aria-label={label}>
      {rules.map((r, i) => (
        <li key={i} className="rule">
          <Icon name={r.icon} size={14} />
          <span>{r.text}</span>
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------ Skeleton -- */

export function Skeleton({ className = "" }: { className?: string }) {
  return <span className={`skeleton ${className}`} aria-hidden="true" />;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="spinner" role={label ? "status" : undefined} aria-label={label}>
      <span aria-hidden="true" />
    </span>
  );
}

/* ---------------------------------------------------------------- Stat -- */

export function Stat({
  label,
  value,
  hint,
  tone,
  icon,
}: {
  label: ReactNode;
  value: ReactNode;
  hint?: ReactNode;
  tone?: Tone;
  icon?: IconName;
}) {
  return (
    <div className={`stat ${tone ? `stat-${tone}` : ""}`}>
      <div className="stat-label">
        {icon && <Icon name={icon} size={14} />}
        {label}
      </div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

/* ---------------------------------------------------------- KeyValue -- */

export function KeyValue({ items }: { items: { label: ReactNode; value: ReactNode }[] }) {
  return (
    <dl className="kv">
      {items.map((it, i) => (
        <div className="kv-row" key={i}>
          <dt>{it.label}</dt>
          <dd>{it.value}</dd>
        </div>
      ))}
    </dl>
  );
}
