import { useId, useState, type FormEvent } from "react";
import { apiClient } from "../api/client";
import { Icon, type IconName } from "../components/Icon";
import { ROLE_LABEL } from "../components/Topbar";
import { Callout } from "../components/ui";
import { useLanguage } from "../i18n/LanguageContext";
import type { RoleId, StateSnapshotResponse } from "../types/api";
import { describeError } from "../utils/errors";
import { cleanName } from "../utils/format";
import { labName } from "../utils/rules";

const DEMO_PASSWORD = "sglab123";

interface DemoAccount {
  id: string;
  role: RoleId;
  name: string;
  detail: string;
  icon: IconName;
}

const PREFERRED: Record<RoleId, string> = { student: "202401001", assistant: "A-01", coordinator: "C-C1", support: "C-SUP" };

function demoAccounts(data: StateSnapshotResponse | null): DemoAccount[] {
  if (!data) return [];
  const out: DemoAccount[] = [];
  const students = data.students.filter((s) => s.active);
  const student = students.find((s) => s.student_id === PREFERRED.student) ?? students[0];
  if (student) out.push({ id: student.student_id, role: "student", name: student.full_name, detail: student.student_id, icon: "monitor" });
  const assistants = data.assistants.filter((a) => a.status === "ACTIVE");
  const assistant = assistants.find((a) => a.assistant_id === PREFERRED.assistant) ?? assistants[0];
  if (assistant)
    out.push({ id: assistant.assistant_id, role: "assistant", name: assistant.full_name, detail: assistant.assistant_id, icon: "clock" });
  const coords = data.coordinators.filter((c) => c.role === "LAB_COORDINATOR");
  const coord = coords.find((c) => c.coordinator_id === PREFERRED.coordinator) ?? coords[0];
  if (coord)
    out.push({
      id: coord.coordinator_id,
      role: "coordinator",
      name: coord.full_name,
      detail: coord.assigned_lab_id ? labName(data, coord.assigned_lab_id) : coord.coordinator_id,
      icon: "calendar",
    });
  const supports = data.coordinators.filter((c) => c.role === "SUPPORT_COORDINATOR");
  const support = supports.find((c) => c.coordinator_id === PREFERRED.support) ?? supports[0];
  if (support) out.push({ id: support.coordinator_id, role: "support", name: support.full_name, detail: support.coordinator_id, icon: "building" });
  return out;
}

export function LoginView({
  data,
  loading,
  loadError,
  theme,
  onToggleTheme,
  onRetry,
  onLogin,
}: {
  data: StateSnapshotResponse | null;
  loading: boolean;
  loadError: unknown;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onRetry: () => void;
  onLogin: (role: RoleId, personaId: string) => void;
}) {
  const { t, lang, toggleLang } = useLanguage();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{ identifier?: string; password?: string }>({});
  const [formError, setFormError] = useState<{ title: string; hint: string } | null>(null);
  const idField = useId();
  const pwField = useId();

  const signIn = async (id: string, pw: string, key: string) => {
    setSubmitting(key);
    setFormError(null);
    try {
      const res = await apiClient.login({ identifier: id, password: pw });
      onLogin(res.role, res.persona_id);
    } catch (err) {
      const e = describeError(err, t, "login");
      setFormError({ title: e.title, hint: e.hint });
    } finally {
      setSubmitting(null);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors: typeof fieldErrors = {};
    if (!identifier.trim()) errors.identifier = t("login.errorIdentifier");
    if (!password) errors.password = t("login.errorPassword");
    setFieldErrors(errors);
    if (errors.identifier || errors.password) {
      document.getElementById(errors.identifier ? idField : pwField)?.focus();
      return;
    }
    void signIn(identifier.trim(), password, "form");
  };

  const accounts = demoAccounts(data);
  const connErr = loadError && !data ? describeError(loadError, t) : null;

  return (
    <div className="login">
      <aside className="login-aside" aria-hidden="false">
        <div className="brand brand-inverse">
          <span className="brand-mark" aria-hidden="true">
            SG
          </span>
          <span className="brand-text">
            <span className="brand-name">SGLab</span>
            <span className="brand-sub">{t("app.tagline")}</span>
          </span>
        </div>
        <div className="login-pitch">
          <h2>{t("login.pitchTitle")}</h2>
          <ul>
            <li>
              <Icon name="monitor" size={18} />
              <span>{t("login.pitch1")}</span>
            </li>
            <li>
              <Icon name="calendar" size={18} />
              <span>{t("login.pitch2")}</span>
            </li>
            <li>
              <Icon name="coins" size={18} />
              <span>{t("login.pitch3")}</span>
            </li>
          </ul>
        </div>
        <p className="login-foot">{t("login.footer")}</p>
      </aside>

      <main className="login-main" id="app-main">
        <div className="login-tools">
          <button type="button" className="btn btn-ghost btn-sm" onClick={toggleLang} aria-label={t("topbar.langAria")}>
            <Icon name="globe" size={16} />
            {lang === "es" ? "English" : "Español"}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={onToggleTheme}
            aria-label={theme === "dark" ? t("topbar.lightMode") : t("topbar.darkMode")}
          >
            <Icon name={theme === "dark" ? "sun" : "moon"} size={18} />
          </button>
        </div>

        <div className="login-card">
          <div className="brand login-brand-mobile">
            <span className="brand-mark" aria-hidden="true">
              SG
            </span>
            <span className="brand-text">
              <span className="brand-name">SGLab</span>
              <span className="brand-sub">{t("app.tagline")}</span>
            </span>
          </div>
          <h1 className="login-title">{t("login.title")}</h1>
          <p className="login-subtitle">{t("login.subtitle")}</p>

          {connErr && (
            <Callout
              tone="danger"
              live="assertive"
              title={t("app.loadErrorTitle")}
              action={
                <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                  {t("app.retry")}
                </button>
              }
            >
              {connErr.hint}
            </Callout>
          )}

          <form className="form" onSubmit={onSubmit} noValidate>
            <div className="field">
              <label htmlFor={idField}>{t("login.identifier")}</label>
              <input
                id={idField}
                className="input"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                aria-invalid={!!fieldErrors.identifier}
                aria-describedby={fieldErrors.identifier ? `${idField}-err` : `${idField}-hint`}
              />
              {fieldErrors.identifier ? (
                <p className="field-error" id={`${idField}-err`}>
                  <Icon name="alert" size={14} />
                  {fieldErrors.identifier}
                </p>
              ) : (
                <p className="field-hint" id={`${idField}-hint`}>
                  {t("login.identifierHint")}
                </p>
              )}
            </div>
            <div className="field">
              <label htmlFor={pwField}>{t("login.password")}</label>
              <div className="input-group">
                <input
                  id={pwField}
                  className="input"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-invalid={!!fieldErrors.password}
                  aria-describedby={fieldErrors.password ? `${pwField}-err` : undefined}
                />
                <button
                  type="button"
                  className="input-addon"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? t("login.hidePassword") : t("login.showPassword")}
                  aria-pressed={showPassword}
                >
                  <Icon name={showPassword ? "eyeOff" : "eye"} size={18} />
                </button>
              </div>
              {fieldErrors.password && (
                <p className="field-error" id={`${pwField}-err`}>
                  <Icon name="alert" size={14} />
                  {fieldErrors.password}
                </p>
              )}
            </div>

            {formError && (
              <Callout tone="danger" live="assertive" title={formError.title}>
                {formError.hint}
              </Callout>
            )}

            <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={submitting !== null}>
              {submitting === "form" ? t("login.signingIn") : t("login.signIn")}
            </button>
          </form>

          <div className="demo-box">
            <div className="demo-head">
              <h2 className="demo-title">{t("login.demoTitle")}</h2>
              <p className="demo-sub">
                {t("login.demoSub")} <code>{DEMO_PASSWORD}</code>
              </p>
            </div>
            {loading && !data ? (
              <p className="muted small">{t("login.loadingAccounts")}</p>
            ) : (
              <ul className="demo-list">
                {accounts.map((acc) => (
                  <li key={acc.id}>
                    <button
                      type="button"
                      className="demo-account"
                      disabled={submitting !== null}
                      onClick={() => {
                        setIdentifier(acc.id);
                        setPassword(DEMO_PASSWORD);
                        void signIn(acc.id, DEMO_PASSWORD, acc.id);
                      }}
                    >
                      <span className="demo-icon">
                        <Icon name={acc.icon} size={18} />
                      </span>
                      <span className="demo-text">
                        <span className="demo-role">{t(ROLE_LABEL[acc.role])}</span>
                        <span className="demo-name">
                          {cleanName(acc.name)} · {acc.detail}
                        </span>
                      </span>
                      <span className="demo-go">
                        {submitting === acc.id ? t("login.signingIn") : <Icon name="arrowRight" size={16} />}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
