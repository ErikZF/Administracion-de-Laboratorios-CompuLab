import { useState, type FormEvent } from "react";
import { ApiError, apiClient } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";
import type { RoleId, StateSnapshotResponse } from "../types/api";

interface LoginViewProps {
  data: StateSnapshotResponse | null;
  loading: boolean;
  loadError: string | null;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onRetry: () => void;
  onLogin: (role: RoleId, personaId: string) => void;
}

const REMEMBERED_ID_KEY = "compulab.rememberedIdentifier";

export function LoginView({
  data,
  loading,
  loadError,
  theme,
  onToggleTheme,
  onRetry,
  onLogin,
}: LoginViewProps) {
  const { lang, toggleLang, t } = useLanguage();
  const [identifier, setIdentifier] = useState(() => {
    try {
      return window.localStorage.getItem(REMEMBERED_ID_KEY) || "";
    } catch {
      return "";
    }
  });
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [showForgotHint, setShowForgotHint] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formData = new FormData(e.currentTarget);
    const rawId = (identifier || String(formData.get("username") ?? "")).trim();
    const rawPassword = password || String(formData.get("password") ?? "");
    if (!rawId) {
      setFormError(t("login.errorEmptyIdentifier"));
      return;
    }
    if (!rawPassword) {
      setFormError(t("login.errorEmptyPassword"));
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const res = await apiClient.login({
        identifier: rawId,
        password: rawPassword,
      });
      try {
        if (rememberMe) {
          window.localStorage.setItem(REMEMBERED_ID_KEY, rawId);
        } else {
          window.localStorage.removeItem(REMEMBERED_ID_KEY);
        }
      } catch {
        // Ignore storage restrictions
      }
      onLogin(res.role, res.persona_id);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setFormError(t("login.errorInvalidCredentials"));
      } else {
        setFormError(
          err instanceof Error ? err.message : t("login.errorInvalidCredentials")
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-shell">
      <header className="login-topbar-minimal">
        <div className="login-brand-minimal">
          <span className="login-brand-mark" aria-hidden="true">
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.1"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M9 3h6" />
              <path d="M10 3v6l-5.2 8.8A2 2 0 0 0 6.5 21h11a2 2 0 0 0 1.7-3.2L14 9V3" />
              <path d="M7.5 15h9" />
            </svg>
          </span>
          <span className="login-brand-name">{t("login.brandTitle")}</span>
        </div>

        <div className="topbar-actions">
          <button
            type="button"
            id="btn-login-lang-toggle"
            className="btn-ghost btn-sm lang-toggle"
            onClick={toggleLang}
            aria-label={t("topbar.langToggleAria")}
            title={t("topbar.langToggleTitle")}
          >
            <span className={lang === "en" ? "is-active" : ""}>EN</span>
            <span className="lang-sep">/</span>
            <span className={lang === "es" ? "is-active" : ""}>ES</span>
          </button>

          <button
            type="button"
            id="btn-login-theme-toggle"
            className="btn-ghost btn-icon theme-toggle"
            onClick={onToggleTheme}
            aria-label={
              theme === "dark" ? t("topbar.switchToLight") : t("topbar.switchToDark")
            }
            title={
              theme === "dark" ? t("topbar.switchToLight") : t("topbar.switchToDark")
            }
          >
            {theme === "dark" ? (
              <svg
                className="icon-sun"
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
              </svg>
            ) : (
              <svg
                className="icon-moon"
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
              </svg>
            )}
          </button>
        </div>
      </header>

      <main className="login-main">
        <div className="login-card-wrap">
          {loadError ? (
            <div className="login-error-banner" role="alert">
              <span>{loadError}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                {t("app.retry")}
              </button>
            </div>
          ) : null}

          <section className="card login-form-card" aria-labelledby="login-heading">
            <div className="login-card-header">
              <p className="login-eyebrow">{t("login.eyebrow")}</p>
              <h1 id="login-heading" className="login-form-title">
                {t("login.heading")}
              </h1>
            </div>

            <form
              className="login-form"
              method="post"
              action="/api/auth/login"
              autoComplete="on"
              onSubmit={handleSubmit}
              noValidate
            >
              <div>
                <label htmlFor="login-identifier" className="sr-only">
                  {t("login.identifierLabel")}
                </label>
                <input
                  id="login-identifier"
                  name="username"
                  type="text"
                  inputMode="email"
                  className="field-input login-input"
                  value={identifier}
                  onChange={(e) => {
                    setIdentifier(e.target.value);
                    if (formError) setFormError(null);
                  }}
                  placeholder={t("login.identifierPlaceholder")}
                  autoComplete="username"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  required
                  aria-invalid={Boolean(formError)}
                  aria-describedby={formError ? "login-form-error" : undefined}
                  autoFocus
                />
              </div>

              <div className="login-password-wrap">
                <label htmlFor="login-password" className="sr-only">
                  {t("login.passwordLabel")}
                </label>
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  className="field-input login-input login-password-input"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (formError) setFormError(null);
                  }}
                  placeholder={t("login.passwordPlaceholder")}
                  autoComplete="current-password"
                  required
                  aria-invalid={Boolean(formError)}
                  aria-describedby={formError ? "login-form-error" : undefined}
                />
                <button
                  type="button"
                  className="login-password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-pressed={showPassword}
                  aria-controls="login-password"
                  aria-label={
                    showPassword ? t("login.hidePassword") : t("login.showPassword")
                  }
                  title={
                    showPassword ? t("login.hidePassword") : t("login.showPassword")
                  }
                >
                  {showPassword ? (
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.9"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
                      <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
                      <line x1="1" y1="1" x2="23" y2="23" />
                    </svg>
                  ) : (
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.9"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                      <circle cx="12" cy="12" r="3" />
                    </svg>
                  )}
                </button>
              </div>

              <div className="login-options-row">
                <label className="login-remember">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                  />
                  <span>{t("login.rememberMe")}</span>
                </label>

                <button
                  type="button"
                  className="login-link-btn"
                  onClick={() => setShowForgotHint((prev) => !prev)}
                >
                  {t("login.forgotPassword")}
                </button>
              </div>

              {showForgotHint ? (
                <div className="login-hint-box">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="10" />
                    <path d="M12 16v-4" />
                    <path d="M12 8h.01" />
                  </svg>
                  <span>{t("login.forgotHint")}</span>
                </div>
              ) : null}

              {formError ? (
                <div id="login-form-error" className="login-form-error" role="alert">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="10" />
                    <line x1="12" y1="8" x2="12" y2="12" />
                    <line x1="12" y1="16" x2="12.01" y2="16" />
                  </svg>
                  <span>{formError}</span>
                </div>
              ) : null}

              <button
                type="submit"
                id="btn-login-submit"
                className="btn btn-primary login-submit"
                disabled={submitting || (loading && !data)}
              >
                {submitting
                  ? t("login.signingIn")
                  : loading && !data
                  ? t("login.loadingAccounts")
                  : t("login.signIn")}
              </button>
            </form>
          </section>
        </div>
      </main>
    </div>
  );
}
