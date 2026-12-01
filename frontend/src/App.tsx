import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient, setAuthToken, setUnauthorizedHandler } from "./api/client";
import { LabRulesModal, MyBookingsModal } from "./components/Modals";
import { ToastRegion, useToasts } from "./components/ToastRegion";
import { Topbar } from "./components/Topbar";
import { useLanguage } from "./i18n/LanguageContext";
import type { RoleId, StateSnapshotResponse } from "./types/api";
import {
  DEFAULT_PERSONA_BY_ROLE,
  resolveSelectedPersonaId,
  ROLES,
} from "./utils/format";
import { AssistantView } from "./views/AssistantView";
import { CoordinatorView } from "./views/CoordinatorView";
import { LoginView } from "./views/LoginView";
import { StudentView } from "./views/StudentView";
import { SupportView } from "./views/SupportView";

const STORAGE_THEME_KEY = "compulab-theme";
const STORAGE_ROLE_KEY = "compulab-role";
const STORAGE_AUTH_KEY = "compulab-auth";
const ROLE_IDS = new Set<string>(ROLES.map((r) => r.id));

interface AuthSession {
  role: RoleId;
  personaId: string;
  token: string;
}

function loadInitialAuth(): AuthSession | null {
  try {
    const raw = localStorage.getItem(STORAGE_AUTH_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AuthSession> | null;
    if (
      parsed &&
      typeof parsed.role === "string" &&
      ROLE_IDS.has(parsed.role) &&
      typeof parsed.personaId === "string" &&
      parsed.personaId.trim().length > 0 &&
      typeof parsed.token === "string" &&
      parsed.token.trim().length > 0
    ) {
      return {
        role: parsed.role as RoleId,
        personaId: parsed.personaId,
        token: parsed.token,
      };
    }
  } catch {
    // Ignore storage access or JSON parse failures.
  }
  return null;
}

function persistAuth(session: AuthSession | null): void {
  try {
    if (session) {
      localStorage.setItem(STORAGE_AUTH_KEY, JSON.stringify(session));
    } else {
      localStorage.removeItem(STORAGE_AUTH_KEY);
    }
  } catch {
    // Ignore storage access failures.
  }
}

function loadInitialRole(initialAuth: AuthSession | null): RoleId {
  if (initialAuth) return initialAuth.role;
  try {
    const saved = localStorage.getItem(STORAGE_ROLE_KEY);
    if (saved && ROLE_IDS.has(saved)) return saved as RoleId;
  } catch {
    // Ignore storage access failures.
  }
  return "student";
}

function getInitialTheme(): "light" | "dark" {
  try {
    const saved = localStorage.getItem(STORAGE_THEME_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // Ignore storage access failures.
  }
  const attr = document.documentElement.getAttribute("data-theme");
  if (attr === "dark" || attr === "light") return attr;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

const TITLE_BY_ROLE: Record<"en" | "es", Record<RoleId | "login", string>> = {
  es: {
    login: "CompuLab — Iniciar sesión",
    student: "CompuLab — Estudiante",
    assistant: "CompuLab — Asistente",
    coordinator: "CompuLab — Coordinación de Laboratorio",
    support: "CompuLab — Coordinación de Soporte",
  },
  en: {
    login: "CompuLab — Sign in",
    student: "CompuLab — Student",
    assistant: "CompuLab — Assistant",
    coordinator: "CompuLab — Lab Coordination",
    support: "CompuLab — Support Coordination",
  },
};

export function App() {
  const { lang, t } = useLanguage();
  const [auth, setAuth] = useState<AuthSession | null>(() => {
    const initial = loadInitialAuth();
    setAuthToken(initial?.token ?? null);
    return initial;
  });
  const [data, setData] = useState<StateSnapshotResponse | null>(null);
  const [loading, setLoading] = useState(() => Boolean(auth));
  const [loadError, setLoadError] = useState<string | null>(null);

  const [activeRole, setActiveRole] = useState<RoleId>(() =>
    loadInitialRole(auth)
  );
  const [selectedLabId, setSelectedLabId] = useState<string | null>(null);
  const [selectedPersonaByRole, setSelectedPersonaByRole] = useState<
    Record<RoleId, string>
  >(() => {
    if (auth) {
      return {
        ...DEFAULT_PERSONA_BY_ROLE,
        [auth.role]: auth.personaId,
      };
    }
    return { ...DEFAULT_PERSONA_BY_ROLE };
  });
  const [theme, setTheme] = useState<"light" | "dark">(getInitialTheme);

  const [labRulesOpen, setLabRulesOpen] = useState(false);
  const [myBookingsOpen, setMyBookingsOpen] = useState(false);

  const { toasts, showToast, dismissToast } = useToasts();

  useEffect(() => {
    document.documentElement.lang = lang;
    const key = auth ? activeRole : "login";
    document.title = TITLE_BY_ROLE[lang][key];
  }, [auth, activeRole, lang]);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem(STORAGE_THEME_KEY, theme);
    } catch {
      // Ignore storage access failures.
    }
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }, []);

  const refreshState = useCallback(async () => {
    const payload = await apiClient.getState();
    setData(payload);
    setSelectedLabId((prev) => {
      if (prev && payload.labs.some((l) => l.lab_id === prev)) return prev;
      return payload.labs[0]?.lab_id || null;
    });
  }, []);

  const tRef = useRef(t);
  tRef.current = t;

  const loadInitialState = useCallback(async () => {
    setLoading(true);
    try {
      await refreshState();
      setLoadError(null);
    } catch (err) {
      setLoadError(
        err instanceof Error ? err.message : tRef.current("app.loadErrorFallback")
      );
    } finally {
      setLoading(false);
    }
  }, [refreshState]);

  const handleLogout = useCallback(() => {
    setAuthToken(null);
    setAuth(null);
    setData(null);
    setLoadError(null);
    setLoading(false);
    setLabRulesOpen(false);
    setMyBookingsOpen(false);
    persistAuth(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleLogout);
    return () => setUnauthorizedHandler(null);
  }, [handleLogout]);

  useEffect(() => {
    setAuthToken(auth?.token ?? null);
    if (auth?.token) {
      void loadInitialState();
    } else {
      setLoading(false);
    }
  }, [auth?.token, loadInitialState]);

  useEffect(() => {
    if (!auth) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (labRulesOpen) setLabRulesOpen(false);
        if (myBookingsOpen) setMyBookingsOpen(false);
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [auth, labRulesOpen, myBookingsOpen]);

  const handleLogin = useCallback(
    (role: RoleId, personaId: string, token: string) => {
      const session: AuthSession = { role, personaId, token };
      setAuthToken(token);
      setAuth(session);
      setActiveRole(role);
      setSelectedPersonaByRole((prev) => ({
        ...prev,
        [role]: personaId,
      }));
      persistAuth(session);
      try {
        localStorage.setItem(STORAGE_ROLE_KEY, role);
      } catch {
        // Ignore storage access failures.
      }
    },
    []
  );

  const selectedPersonaId = resolveSelectedPersonaId(
    data,
    activeRole,
    selectedPersonaByRole
  );

  if (!auth) {
    return (
      <>
        <a className="skip-link" href="#app-main">
          {t("app.skipToMain")}
        </a>
        <LoginView
          data={data}
          loading={loading}
          loadError={loadError}
          theme={theme}
          onToggleTheme={toggleTheme}
          onRetry={() => void loadInitialState()}
          onLogin={handleLogin}
        />
        <ToastRegion
          toasts={toasts}
          onDismiss={dismissToast}
          onUndoError={(msg) => showToast(msg, { kind: "error" })}
        />
      </>
    );
  }

  return (
    <>
      <a className="skip-link" href="#app-main">
        {t("app.skipToMain")}
      </a>

      <Topbar
        data={data}
        activeRole={activeRole}
        selectedPersonaId={selectedPersonaId}
        theme={theme}
        onToggleTheme={toggleTheme}
        onOpenMyBookings={() => setMyBookingsOpen(true)}
        onOpenLabRules={() => setLabRulesOpen(true)}
        onLogout={handleLogout}
      />

      <main id="app-main" className="app-main" tabIndex={-1}>
        {loading && (
          <section id="skeleton-view" aria-label={t("app.loadingWorkspace")}>
            <div className="page-header">
              <div className="skeleton-stack">
                <div className="skeleton skeleton-title" />
                <div className="skeleton skeleton-subtitle" />
              </div>
              <div className="skeleton skeleton-pill" />
            </div>
            <div className="bento-grid">
              <div className="card span-8">
                <div className="skeleton skeleton-block" />
              </div>
              <div className="card span-4">
                <div className="skeleton skeleton-block" />
              </div>
            </div>
          </section>
        )}

        {!loading && loadError && (
          <div className="card">
            <h1 className="card-title">{t("app.loadErrorTitle")}</h1>
            <p className="card-desc">{loadError}</p>
            <div>
              <button
                type="button"
                className="btn-primary"
                onClick={() => window.location.reload()}
              >
                {t("app.retry")}
              </button>
            </div>
          </div>
        )}

        {!loading && !loadError && data && (
          <div id="role-mount">
            {activeRole === "student" && (
              <StudentView
                data={data}
                selectedPersonaId={selectedPersonaId}
                selectedLabId={selectedLabId}
                onRefresh={refreshState}
                onToast={showToast}
              />
            )}
            {activeRole === "assistant" && (
              <AssistantView
                data={data}
                selectedPersonaId={selectedPersonaId}
                selectedLabId={selectedLabId}
                onRefresh={refreshState}
                onToast={showToast}
              />
            )}
            {activeRole === "coordinator" && (
              <CoordinatorView
                data={data}
                selectedPersonaId={selectedPersonaId}
                onRefresh={refreshState}
                onToast={showToast}
              />
            )}
            {activeRole === "support" && (
              <SupportView
                data={data}
                selectedPersonaId={selectedPersonaId}
                onRefresh={refreshState}
                onToast={showToast}
              />
            )}
          </div>
        )}
      </main>

      <ToastRegion
        toasts={toasts}
        onDismiss={dismissToast}
        onUndoError={(msg) => showToast(msg, { kind: "error" })}
      />

      <LabRulesModal
        open={labRulesOpen}
        onClose={() => setLabRulesOpen(false)}
      />

      <MyBookingsModal
        open={myBookingsOpen}
        onClose={() => setMyBookingsOpen(false)}
        data={data}
        studentId={selectedPersonaId}
      />
    </>
  );
}
export default App;
