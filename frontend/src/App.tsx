import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient } from "./api/client";
import { Icon } from "./components/Icon";
import { ToastRegion, useToasts } from "./components/ToastRegion";
import { ROLE_LABEL, Topbar } from "./components/Topbar";
import { Skeleton } from "./components/ui";
import { useLanguage } from "./i18n/LanguageContext";
import type { TranslateFn } from "./i18n/translations";
import type { AdvanceClockRequest, RoleId, StateSnapshotResponse } from "./types/api";
import { describeError } from "./utils/errors";
import { labName } from "./utils/rules";
import { AssistantView } from "./views/AssistantView";
import { CoordinatorView } from "./views/CoordinatorView";
import { LoginView } from "./views/LoginView";
import { StudentView } from "./views/StudentView";
import { SupportView } from "./views/SupportView";

const STORAGE_THEME_KEY = "sglab-theme";
const STORAGE_AUTH_KEY = "sglab-auth";
const ROLE_IDS: RoleId[] = ["student", "assistant", "coordinator", "support"];
/** Background refresh so "open/closed", no-shows and the clock stay current. */
const POLL_MS = 30000;

interface AuthSession {
  role: RoleId;
  personaId: string;
}

function loadAuth(): AuthSession | null {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_AUTH_KEY) ?? "null") as Partial<AuthSession> | null;
    if (parsed && ROLE_IDS.includes(parsed.role as RoleId) && typeof parsed.personaId === "string" && parsed.personaId) {
      return { role: parsed.role as RoleId, personaId: parsed.personaId };
    }
  } catch {
    // Ignore storage access or JSON parse failures.
  }
  return null;
}

function saveAuth(session: AuthSession | null): void {
  try {
    if (session) localStorage.setItem(STORAGE_AUTH_KEY, JSON.stringify(session));
    else localStorage.removeItem(STORAGE_AUTH_KEY);
  } catch {
    // Ignore storage access failures.
  }
}

function initialTheme(): "light" | "dark" {
  const attr = document.documentElement.getAttribute("data-theme");
  if (attr === "dark" || attr === "light") return attr;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export interface Persona {
  name: string;
  meta: string;
  exists: boolean;
}

function resolvePersona(data: StateSnapshotResponse | null, auth: AuthSession, t: TranslateFn): Persona {
  if (!data) return { name: "", meta: auth.personaId, exists: true };
  if (auth.role === "student") {
    const s = data.students.find((x) => x.student_id === auth.personaId);
    return { name: s?.full_name ?? "", meta: s ? `${t("common.carne")} ${s.student_id}` : "", exists: !!s };
  }
  if (auth.role === "assistant") {
    const a = data.assistants.find((x) => x.assistant_id === auth.personaId);
    return {
      name: a?.full_name ?? "",
      meta: a ? `${a.assistant_id} · ${t("common.category", { cat: a.category })}` : "",
      exists: !!a,
    };
  }
  const c = data.coordinators.find((x) => x.coordinator_id === auth.personaId);
  return {
    name: c?.full_name ?? "",
    meta: c ? (c.assigned_lab_id ? labName(data, c.assigned_lab_id) : t("role.supportLong")) : "",
    exists: !!c,
  };
}

export function App() {
  const { t } = useLanguage();
  const [data, setData] = useState<StateSnapshotResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [auth, setAuth] = useState<AuthSession | null>(loadAuth);
  const [theme, setTheme] = useState<"light" | "dark">(initialTheme);
  const { toasts, showToast, dismissToast } = useToasts();
  const tRef = useRef(t);
  tRef.current = t;

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem(STORAGE_THEME_KEY, theme);
    } catch {
      // Ignore storage access failures.
    }
  }, [theme]);

  const refreshState = useCallback(async () => {
    const payload = await apiClient.getState();
    setData(payload);
    setLoadError(null);
  }, []);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    try {
      await refreshState();
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoading(false);
    }
  }, [refreshState]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  // Silent background refresh while the tab is visible.
  useEffect(() => {
    if (!auth) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") refreshState().catch(() => undefined);
    }, POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") refreshState().catch(() => undefined);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [auth, refreshState]);

  const persona = auth ? resolvePersona(data, auth, t) : null;

  // A persona that no longer exists (e.g. after a data reset) ends the session.
  useEffect(() => {
    if (auth && data && persona && !persona.exists) {
      setAuth(null);
      saveAuth(null);
    }
  }, [auth, data, persona]);

  useEffect(() => {
    const viewTitle = auth ? t(`title.${auth.role}` as const) : t("title.login");
    document.title = `${viewTitle} · SGLab`;
  }, [auth, t]);

  const handleLogin = useCallback((role: RoleId, personaId: string) => {
    const session = { role, personaId };
    setAuth(session);
    saveAuth(session);
    window.scrollTo(0, 0);
  }, []);

  const handleLogout = useCallback(() => {
    setAuth(null);
    saveAuth(null);
  }, []);

  const handleAdvanceClock = useCallback(
    async (body: AdvanceClockRequest) => {
      try {
        const res = await apiClient.advanceClock(body);
        await refreshState();
        showToast(tRef.current("app.clockUpdated", { time: res.clock_display }), { kind: "info" });
      } catch (err) {
        const e = describeError(err, tRef.current);
        showToast(
          e.code === "SERVER_ERROR" ? tRef.current("app.clockUnavailable") : e.title,
          { kind: "error", detail: e.code === "SERVER_ERROR" ? tRef.current("app.clockUnavailableHint") : e.hint }
        );
      }
    },
    [refreshState, showToast]
  );

  const handleResetDemo = useCallback(async () => {
    try {
      await apiClient.resetDemo();
      await refreshState();
      showToast(tRef.current("app.demoReset"), { kind: "success" });
    } catch (err) {
      const e = describeError(err, tRef.current);
      showToast(e.title, { kind: "error", detail: e.hint });
    }
  }, [refreshState, showToast]);

  const toastRegion = (
    <ToastRegion toasts={toasts} onDismiss={dismissToast} onUndoError={(msg) => showToast(msg, { kind: "error" })} />
  );

  if (!auth || !persona) {
    return (
      <>
        <LoginView
          data={data}
          loading={loading}
          loadError={loadError}
          theme={theme}
          onToggleTheme={() => setTheme((p) => (p === "dark" ? "light" : "dark"))}
          onRetry={() => void loadInitial()}
          onLogin={handleLogin}
        />
        {toastRegion}
      </>
    );
  }

  const err = loadError ? describeError(loadError, t) : null;

  return (
    <>
      <a className="skip-link" href="#app-main">
        {t("app.skipToMain")}
      </a>
      <Topbar
        data={data}
        role={auth.role}
        personaId={auth.personaId}
        personaName={persona.name || auth.personaId}
        personaMeta={persona.meta}
        theme={theme}
        onToggleTheme={() => setTheme((p) => (p === "dark" ? "light" : "dark"))}
        onAdvanceClock={handleAdvanceClock}
        onResetDemo={handleResetDemo}
        onLogout={handleLogout}
      />
      <main id="app-main" className="main" tabIndex={-1} aria-busy={loading}>
        {loading && !data && (
          <div className="page" aria-label={t("app.loading")}>
            <Skeleton className="sk-title" />
            <Skeleton className="sk-line" />
            <div className="grid-2">
              <Skeleton className="sk-card" />
              <Skeleton className="sk-card" />
            </div>
          </div>
        )}

        {!data && !loading && err && (
          <div className="page">
            <div className="error-page" role="alert">
              <Icon name="alert" size={28} />
              <h1>{t("app.loadErrorTitle")}</h1>
              <p>{err.hint}</p>
              <button type="button" className="btn btn-primary" onClick={() => void loadInitial()}>
                <Icon name="refresh" />
                {t("app.retry")}
              </button>
            </div>
          </div>
        )}

        {data && (
          <div className="page" data-role={auth.role} aria-label={t(ROLE_LABEL[auth.role])}>
            {auth.role === "student" && (
              <StudentView data={data} personaId={auth.personaId} onRefresh={refreshState} onToast={showToast} />
            )}
            {auth.role === "assistant" && (
              <AssistantView data={data} personaId={auth.personaId} onRefresh={refreshState} onToast={showToast} />
            )}
            {auth.role === "coordinator" && (
              <CoordinatorView data={data} personaId={auth.personaId} onRefresh={refreshState} onToast={showToast} />
            )}
            {auth.role === "support" && (
              <SupportView data={data} personaId={auth.personaId} onRefresh={refreshState} onToast={showToast} />
            )}
          </div>
        )}
      </main>
      {toastRegion}
    </>
  );
}

export default App;
