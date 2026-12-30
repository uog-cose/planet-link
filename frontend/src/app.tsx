import {
  lazy,
  Suspense,
  useEffect,
  useState,
  type ComponentType,
  type Dispatch,
  type LazyExoticComponent,
  type SetStateAction,
} from "react";
import { Routes, Route, useLocation, useNavigate } from "react-router-dom";
import {
  api,
  setClientAuthenticated,
  refreshSession,
  hasClientSessionCookie,
} from "./api";
import { Login } from "./pages/auth/Login";
import { ErrorPage, AppErrorBoundary } from "./components/feedback/ErrorPage";
import { Shell } from "./components/layout/Shell";
import { YouthAccessGate } from "./features/behaviour/components/YouthAccessGate";
import { User } from "./types";
import { ToastProvider, useToast } from "./components/ToastProvider";
import { AwardCelebration } from "./components/AwardCelebration";
import { flushOfflineQueue } from "./offlineQueue";
import { DashboardIdentityContext } from "./hooks/useDashboardData";

function lazyPage(
  loader: () => Promise<any>,
  name: string,
): LazyExoticComponent<ComponentType<any>> {
  return lazy(async () => {
    const module = await loader();
    return { default: module[name] as ComponentType<any> };
  });
}
const ResetPassword = lazyPage(
  () => import("./pages/auth/ResetPassword"),
  "ResetPassword",
);
const ChangePassword = lazyPage(
  () => import("./pages/auth/ChangePassword"),
  "ChangePassword",
);
const Public = lazyPage(() => import("./pages/public/Public"), "Public");
const PublicPointsRequest = lazyPage(
  () => import("./pages/public/PublicPointsRequest"),
  "PublicPointsRequest",
);
const AttendanceCheckIn = lazyPage(
  () => import("./pages/youth/AttendanceCheckIn"),
  "AttendanceCheckIn",
);
const Privacy = lazyPage(() => import("./pages/Privacy"), "Privacy");
const Cookies = lazyPage(() => import("./pages/Cookies"), "Cookies");
const Guide = lazyPage(() => import("./pages/Guide"), "Guide");

function BootLoading() {
  return (
    <div className="app-loading">
      <div className="boot-skeleton">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}

function GlobalApiErrorNotice() {
  const { show } = useToast();
  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent).detail || {};
      if (Number(detail.status) === 401 || Number(detail.status) === 423) return;
      show(
        String(detail.message || "Something went wrong. Please try again."),
        "error",
      );
    };
    window.addEventListener("yq-api-error", handler);
    return () => window.removeEventListener("yq-api-error", handler);
  }, [show]);
  return null;
}
const IDLE_TIMEOUT_MS = 12 * 60 * 60 * 1000;
const ACTIVITY_SYNC_INTERVAL_MS = 5 * 60 * 1000;
const CLIENT_ACTIVITY_KEY = "yq_last_activity_at";

function IdleSessionGuard({
  auth,
  setAuth,
}: {
  auth: User | null;
  setAuth: Dispatch<SetStateAction<User | null>>;
}) {
  const navigate = useNavigate();

  useEffect(() => {
    if (!auth) return;

    let expired = false;
    let timeoutId = 0;
    let lastActivity = 0;
    try {
      lastActivity = Number(localStorage.getItem(CLIENT_ACTIVITY_KEY));
    } catch {
      // The server remains authoritative if browser storage is unavailable.
    }
    if (!Number.isFinite(lastActivity) || lastActivity <= 0 || lastActivity > Date.now()) {
      lastActivity = Date.now();
      try { localStorage.setItem(CLIENT_ACTIVITY_KEY, String(lastActivity)); } catch {}
    }
    let lastLocalSync = lastActivity;
    let lastServerSync = 0;

    const expireSession = async () => {
      if (expired) return;
      expired = true;
      window.clearTimeout(timeoutId);
      void api("/auth/logout/", { method: "POST" }).catch(() => {
        // The server also revokes expired refresh-token families on the next request.
      });
      try { localStorage.removeItem(CLIENT_ACTIVITY_KEY); } catch {}
      setClientAuthenticated(false);
      setAuth(null);
      navigate("/login", { replace: true, state: { sessionExpired: true } });
    };

    const checkIdle = () => {
      if (expired) return;
      const remaining = IDLE_TIMEOUT_MS - (Date.now() - lastActivity);
      if (remaining <= 0) {
        void expireSession();
        return;
      }
      timeoutId = window.setTimeout(checkIdle, remaining + 50);
    };

    const recordActivity = () => {
      if (expired) return;
      const now = Date.now();
      if (now - lastActivity >= IDLE_TIMEOUT_MS) {
        void expireSession();
        return;
      }
      lastActivity = now;
      if (now - lastLocalSync >= 1000) {
        try { localStorage.setItem(CLIENT_ACTIVITY_KEY, String(now)); } catch {}
        lastLocalSync = now;
      }
      window.clearTimeout(timeoutId);
      checkIdle();

      if (now - lastServerSync >= ACTIVITY_SYNC_INTERVAL_MS) {
        lastServerSync = now;
        void api("/auth/activity/", { method: "POST" }).catch((error) => {
          if (Number((error as { status?: number })?.status) === 401) {
            void expireSession();
          }
        });
      }
    };

    const syncOtherTabs = (event: StorageEvent) => {
      if (event.key !== CLIENT_ACTIVITY_KEY || !event.newValue) return;
      const sharedActivity = Number(event.newValue);
      if (Number.isFinite(sharedActivity) && sharedActivity > lastActivity) {
        lastActivity = sharedActivity;
        window.clearTimeout(timeoutId);
        checkIdle();
      }
    };

    const checkOnReturn = () => {
      if (document.visibilityState === "visible") checkIdle();
    };

    const activityEvents: Array<keyof DocumentEventMap> = [
      "pointerdown", "keydown", "touchstart", "wheel", "scroll",
    ];
    const recordPointerMovement = () => {
      if (Date.now() - lastActivity >= 30_000) recordActivity();
    };
    activityEvents.forEach((eventName) =>
      document.addEventListener(eventName, recordActivity, { passive: true }),
    );
    document.addEventListener("pointermove", recordPointerMovement, { passive: true });
    window.addEventListener("storage", syncOtherTabs);
    document.addEventListener("visibilitychange", checkOnReturn);
    checkIdle();

    return () => {
      expired = true;
      window.clearTimeout(timeoutId);
      activityEvents.forEach((eventName) =>
        document.removeEventListener(eventName, recordActivity),
      );
      document.removeEventListener("pointermove", recordPointerMovement);
      window.removeEventListener("storage", syncOtherTabs);
      document.removeEventListener("visibilitychange", checkOnReturn);
    };
  }, [auth, navigate, setAuth]);

  return null;
}

export function App() {
  const [auth, setAuth] = useState<User | null>(null);
  const location = useLocation();
  useEffect(() => {
    const path = location.pathname;
    let label = "Youth Quest";
    if (path === "/public" || path.startsWith("/public/"))
      label = "Community Board";
    else if (path === "/login") label = "Sign in";
    else if (path === "/privacy") label = "Privacy";
    else if (path === "/cookies") label = "Cookies";
    else if (path === "/help") label = "Guide";
    else if (path === "/")
      label =
        auth?.role === "admin"
          ? "Admin Control Room"
          : auth?.role === "worker"
            ? "Youth Worker Hub"
            : "Your Quest";
    else if (path.startsWith("/games/")) label = "Challenge";
    else if (path === "/games") label = "Games";
    else if (path.startsWith("/rewards")) label = "Rewards";
    else if (path.startsWith("/activity")) label = "Activity";
    else if (path.startsWith("/drawings")) label = "Creative Quest";
    else if (path.startsWith("/notifications")) label = "Notifications";
    else if (path.startsWith("/worker/points")) label = "Points Approval";
    else if (path.startsWith("/worker/games")) label = "Game Library";
    else if (path.startsWith("/worker")) label = "Youth Worker";
    else if (path.startsWith("/admin")) label = "Admin";
    else if (path.startsWith("/profile")) label = "Profile";
    document.title =
      label === "Youth Quest" ? "Youth Quest" : `${label} · Youth Quest`;
  }, [location.pathname, auth?.role]);
  useEffect(() => {
    setClientAuthenticated(Boolean(auth));
  }, [auth]);
  useEffect(() => {
    if (!auth) return;
    const flush = () => {
      void flushOfflineQueue();
    };
    flush();
    window.addEventListener("online", flush);
    window.addEventListener("focus", flush);
    document.addEventListener("visibilitychange", flush);
    const timer = window.setInterval(flush, 30000);
    return () => {
      window.removeEventListener("online", flush);
      window.removeEventListener("focus", flush);
      document.removeEventListener("visibilitychange", flush);
      window.clearInterval(timer);
    };
  }, [auth]);
  useEffect(() => {
    const stopWheel = (e: WheelEvent) => {
      const el = e.target as HTMLInputElement | null;
      if (el?.tagName === "INPUT" && el.type === "number") e.preventDefault();
    };
    document.addEventListener("wheel", stopWheel, { passive: false });
    return () => document.removeEventListener("wheel", stopWheel);
  }, []);
  const [booting, setBooting] = useState(hasClientSessionCookie());
  useEffect(() => {
    let cancelled = false;
    if (!hasClientSessionCookie()) {
      setBooting(false);
      return () => {
        cancelled = true;
      };
    }
    (async () => {
      try {
        const x = await api<{
          authenticated: boolean;
          user: User | null;
          theme?: string;
          themeConfig?: Record<string, string>;
        }>("/auth/me/");
        if (x.theme) document.documentElement.dataset.theme = x.theme;
        if (x.themeConfig)
          import("./theme").then(({ applyTheme }) =>
            applyTheme(x.themeConfig!, x.theme),
          );
        if (!cancelled) {
          setClientAuthenticated(Boolean(x.user));
          setAuth(x.user);
        }
      } catch {
        if (await refreshSession()) {
          try {
            const x = await api<{
              authenticated: boolean;
              user: User | null;
              theme?: string;
              themeConfig?: Record<string, string>;
            }>("/auth/me/");
            if (x.theme) document.documentElement.dataset.theme = x.theme;
            if (x.themeConfig)
              import("./theme").then(({ applyTheme }) =>
                applyTheme(x.themeConfig!, x.theme),
              );
            if (!cancelled) {
              setClientAuthenticated(Boolean(x.user));
              setAuth(x.user);
            }
          } catch {
            if (!cancelled) {
              setClientAuthenticated(false);
              setAuth(null);
            }
          }
        } else if (!cancelled) {
          setClientAuthenticated(false);
          setAuth(null);
        }
      } finally {
        if (!cancelled) setBooting(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  if (booting) return <BootLoading />;
  const dashboardIdentity = auth
    ? `${auth.role}:${auth.username}`
    : "";
  return (
    <DashboardIdentityContext.Provider value={dashboardIdentity}>
    <ToastProvider>
      <GlobalApiErrorNotice />
      <IdleSessionGuard auth={auth} setAuth={setAuth} />
      <AwardCelebration
        enabled={Boolean(auth) && location.pathname !== "/login"}
      />
      <AppErrorBoundary>
        <Suspense fallback={<BootLoading />}>
          <Routes>
          <Route
            path="/login"
            element={
              <Login
                onLogin={(u) => {
                  setClientAuthenticated(true);
                  setAuth(u);
                }}
              />
            }
          />
          <Route path="/public" element={<Public />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/cookies" element={<Cookies />} />
          <Route path="/help" element={<Guide auth={auth} />} />
          <Route path="/public/points" element={<PublicPointsRequest />} />
          <Route
            path="/public/map/:instanceId/:mapAccess"
            element={<Public />}
          />
          <Route
            path="/reset-password"
            element={<ResetPassword onLoggedOut={() => setAuth(null)} />}
          />
          <Route
            path="/change-password"
            element={
              auth?.role === "youth" ? (
                <YouthAccessGate auth={auth} setAuth={setAuth} />
              ) : (
                <ChangePassword onLoggedOut={() => setAuth(null)} />
              )
            }
          />
          <Route path="/check-in" element={<AttendanceCheckIn />} />
          <Route
            path="*"
            element={
              auth?.role === "youth" ? (
                <YouthAccessGate auth={auth} setAuth={setAuth} />
              ) : (
                <Shell auth={auth} setAuth={setAuth} />
              )
            }
          />
          <Route path="*" element={<ErrorPage kind="404" />} />
          </Routes>
        </Suspense>
      </AppErrorBoundary>
    </ToastProvider>
    </DashboardIdentityContext.Provider>
  );
}
