import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useState,
  type ComponentType,
  type LazyExoticComponent,
} from "react";
import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { api, setClientAuthenticated } from "../../api";
import { CONFIG } from "../../config";
import { t } from "../../i18n";
import { BehaviourPage } from "../../features/behaviour/BehaviourPage";
import {
  Gamepad2,
  HelpCircle,
  Gift,
  Home,
  LogOut,
  MapPinned,
  Palette,
  QrCode,
  SlidersHorizontal,
  Users,
  Target,
  Building2,
  History,
  UserRound,
  BarChart3,
  CalendarDays,
  Bell,
  Trash2,
  ClipboardCheck,
  type LucideIcon,
} from "lucide-react";
import { User } from "../../types";
import { ErrorPage } from "../feedback/ErrorPage";
import { Loading } from "../feedback/Loading";
import { NotificationBell } from "../NotificationBell";
import { OfflineBanner } from "../OfflineBanner";
import { PwaInstallPrompt } from "../PwaInstallPrompt";
import { celebrateAward } from "../AwardCelebration";
import type { AwardDetail } from "../AwardCelebration";
import { PhoneNotificationPrompt } from "../PhoneNotificationPrompt";
import { MilestoneAvatar } from "../MilestoneAvatar";
import { applyTheme } from "../../theme";
import { CommandPalette } from "../CommandPalette";
import { notificationTargetUrl } from "../../utils/notificationUrl";
import { useDashboardData } from "../../hooks/useDashboardData";
import { onIdle } from "../../utils/idle";

const pageLoaders = {
  ChangePassword: () => import("../../pages/auth/ChangePassword"),
  YouthDashboard: () => import("../../pages/youth/Dashboard"),
  Challenges: () => import("../../pages/youth/Challenges"),
  BenchmarkGame: () => import("../../pages/youth/BenchmarkGame"),
  Skills: () => import("../../pages/youth/Skills"),
  Rewards: () => import("../../pages/youth/Rewards"),
  Drawings: () => import("../../pages/youth/Drawings"),
  Worker: () => import("../../pages/worker/Worker"),
  Attendance: () => import("../../pages/worker/Attendance"),
  Groups: () => import("../../pages/worker/Groups"),
  Admin: () => import("../../pages/admin/Admin"),
  Guide: () => import("../../pages/Guide"),
  Privacy: () => import("../../pages/Privacy"),
  Cookies: () => import("../../pages/Cookies"),
  ControlSurfaces: () => import("../../pages/admin/ControlSurfaces"),
  AdminStats: () => import("../../pages/admin/AdminStats"),
  AdminConfig: () => import("../../pages/admin/AdminConfig"),
  ThemeEditor: () => import("../../pages/admin/ThemeEditor"),
  PointsApproval: () => import("../../pages/worker/PointsApproval"),
  PasswordResetQr: () => import("../../pages/admin/PasswordResetQr"),
  GameEditor: () => import("../../pages/admin/GameEditor"),
  Accounts: () => import("../../pages/staff/Accounts"),
  RewardsConfig: () => import("../../pages/staff/RewardsConfig"),
  SkillsConfig: () => import("../../pages/staff/SkillsConfig"),
  Notifications: () => import("../../pages/Notifications"),
  NotificationSettings: () => import("../../pages/NotificationSettings"),
  NotificationSounds: () => import("../../pages/admin/NotificationSounds"),
  MapEvent: () => import("../../pages/admin/MapEvent"),
  Activity: () => import("../../pages/youth/Activity"),
  Explorer: () => import("../../pages/youth/Explorer"),
  PointsQr: () => import("../../pages/youth/PointsQr"),
  ProgrammeInstances: () => import("../../pages/admin/ProgrammeInstances"),
  PeopleGroups: () => import("../../pages/admin/PeopleGroups"),
} as const;

function lazyPage<K extends keyof typeof pageLoaders>(
  name: K,
): LazyExoticComponent<ComponentType<any>> {
  return lazy(async () => {
    const module = await pageLoaders[name]();
    return {
      default: (module as Record<string, any>)[name] as ComponentType<any>,
    };
  });
}

const ChangePassword = lazyPage("ChangePassword");
const YouthDashboard = lazyPage("YouthDashboard");
const Challenges = lazyPage("Challenges");
const BenchmarkGame = lazyPage("BenchmarkGame");
const Skills = lazyPage("Skills");
const Rewards = lazyPage("Rewards");
const Drawings = lazyPage("Drawings");
const Worker = lazyPage("Worker");
const Attendance = lazyPage("Attendance");
const Groups = lazyPage("Groups");
const Admin = lazyPage("Admin");
const Guide = lazyPage("Guide");
const Privacy = lazyPage("Privacy");
const Cookies = lazyPage("Cookies");
const ControlSurfaces = lazyPage("ControlSurfaces");
const AdminStats = lazyPage("AdminStats");
const AdminConfig = lazyPage("AdminConfig");
const ThemeEditor = lazyPage("ThemeEditor");
const PointsApproval = lazyPage("PointsApproval");
const PasswordResetQr = lazyPage("PasswordResetQr");
const GameEditor = lazyPage("GameEditor");
const Accounts = lazyPage("Accounts");
const RewardsConfig = lazyPage("RewardsConfig");
const SkillsConfig = lazyPage("SkillsConfig");
const Notifications = lazyPage("Notifications");
const NotificationSettings = lazyPage("NotificationSettings");
const NotificationSounds = lazyPage("NotificationSounds");
const MapEvent = lazyPage("MapEvent");
const Activity = lazyPage("Activity");
const Explorer = lazyPage("Explorer");
const PointsQr = lazyPage("PointsQr");
const ProgrammeInstances = lazyPage("ProgrammeInstances");
const PeopleGroups = lazyPage("PeopleGroups");

function preloadPage<K extends keyof typeof pageLoaders>(name: K) {
  void pageLoaders[name]().catch(() => {});
}

function preloadRoute(path: string, role: User["role"]) {
  if (path === "/") {
    preloadPage(
      role === "youth"
        ? "YouthDashboard"
        : role === "worker"
          ? "Worker"
          : "Admin",
    );
    return;
  }
  if (path.startsWith("/games/")) return preloadPage("BenchmarkGame");
  const routes: Record<string, keyof typeof pageLoaders> = {
    "/games": "Challenges",
    "/challenges": "Challenges",
    "/rewards": "Rewards",
    "/activity": "Activity",
    "/points-qr": "PointsQr",
    "/profile": "Explorer",
    "/skills": "Skills",
    "/drawings": "Drawings",
    "/notifications": "Notifications",
    "/notifications/settings": "NotificationSettings",
    "/worker": "Worker",
    "/worker/points": "PointsApproval",
    "/worker/accounts": "Accounts",
    "/worker/games": "GameEditor",
    "/worker/scratch-cards": "RewardsConfig",
    "/worker/skills": "SkillsConfig",
    "/worker/map-event": "MapEvent",
    "/groups": "Groups",
    "/attendance": "Attendance",
    "/admin": "Admin",
    "/admin/stats": "AdminStats",
    "/admin/instances": "ProgrammeInstances",
    "/admin/people": "PeopleGroups",
    "/admin/control-surfaces": "ControlSurfaces",
    "/admin/config": "AdminConfig",
    "/admin/theme": "ThemeEditor",
    "/admin/games": "GameEditor",
    "/admin/accounts": "Accounts",
    "/admin/password-reset-qr": "PasswordResetQr",
    "/admin/notification-sounds": "NotificationSounds",
    "/admin/map-event": "MapEvent",
    "/admin/scratch-cards": "RewardsConfig",
    "/admin/skills": "SkillsConfig",
    "/help": "Guide",
    "/privacy": "Privacy",
    "/cookies": "Cookies",
  };
  const page = routes[path];
  if (page) preloadPage(page);
}

function notificationToAward(n: any): AwardDetail {
  const negative =
    n.kind === "penalty" ||
    n.kind === "behaviour" ||
    /^[-−]\d+\s*XP/i.test(String(n.title));
  const reward = n.kind === "reward";
  const xpMatch =
    String(n.title || "").match(/([+-]\d+)\s*XP/i) ||
    String(n.body || "").match(/([+-]\d+)\s*XP/i);
  const xp = xpMatch ? Number(xpMatch[1]) : undefined;
  const performance =
    typeof n.performance === "number" ? n.performance : undefined;
  const declined =
    n.kind === "approval" && /declined|rejected/i.test(String(n.title));
  const kind: AwardDetail["kind"] = declined
    ? "approval-rejected"
    : n.kind === "behaviour"
      ? "behaviour"
      : n.kind === "behaviour_revoked"
        ? "behaviour-revoked"
        : negative
          ? "penalty"
          : reward
            ? "reward"
            : n.kind === "game"
              ? "game-score"
              : n.kind === "approval"
                ? "approval"
                : n.kind === "help"
                  ? "help"
                  : "xp";
  return {
    notificationId: Number(n.id),
    title: n.title,
    xp: reward ? undefined : xp,
    body: n.body,
    kind,
    performance,
    url: notificationTargetUrl(n.url),
  };
}

function YouthAwardWatcher({ role }: { role: string }) {
  useEffect(() => {
    if (role !== "youth" && role !== "worker" && role !== "admin") return;
    let alive = true;
    const storageKey = `yq-popup-seen:${role}`;
    const seen = new Set<number>();
    try {
      JSON.parse(sessionStorage.getItem(storageKey) || "[]").forEach(
        (id: any) => {
          const n = Number(id);
          if (Number.isFinite(n)) seen.add(n);
        },
      );
    } catch {}
    const remember = (id: number) => {
      seen.add(id);
      try {
        sessionStorage.setItem(
          storageKey,
          JSON.stringify([...seen].slice(-250)),
        );
      } catch {}
    };
    let reconcileInFlight = false;
    const claim = async (ids: number[]) => {
      if (!ids.length) return { ids: new Set<number>(), items: [] as any[] };
      try {
        const r = await api<any>("/notifications/popup-delivered/", {
          method: "POST",
          body: JSON.stringify({ ids }),
        });
        return {
          ids: new Set<number>((r.ids || []).map((x: any) => Number(x))),
          items: Array.isArray(r.items) ? r.items : [],
        };
      } catch {
        return { ids: new Set<number>(), items: [] as any[] };
      }
    };
    const showItems = (items: any[]) => {
      if (!alive) return;
      // The server's popup_delivered_at is the durable claim; sessionStorage also protects
      // against duplicate delivery across SSE reconnects and simultaneous push events.
      items
        .slice()
        .sort(
          (a, b) =>
            new Date(a.created_at || 0).getTime() -
              new Date(b.created_at || 0).getTime() ||
            Number(a.id) - Number(b.id),
        )
        .forEach((n: any) => {
          const id = Number(n.id ?? n.notificationId);
          if (!Number.isFinite(id) || seen.has(id)) return;
          remember(id);
          window.dispatchEvent(
            new CustomEvent("yq-notification-received", {
              detail: { ...n, id },
            }),
          );
          celebrateAward(notificationToAward({ ...n, id }));
        });
    };
    const acceptItems = async (items: any[]) => {
      const fresh = items.filter(
        (n: any) => Number.isFinite(Number(n.id)) && !seen.has(Number(n.id)),
      );
      if (!fresh.length) return;
      const claimed = await claim(fresh.map((n: any) => Number(n.id)));
      // Only display items this client successfully claimed, preventing multiple tabs
      // from displaying the same popup. Preserve stream order.
      showItems(claimed.items);
    };
    const handlePush = (n: any) => {
      if (!alive || !n) return;
      const id = Number(n.id ?? n.notificationId);
      if (!Number.isFinite(id) || seen.has(id)) return;
      void acceptItems([{ ...n, id }]);
    };
    const onPush = (e: Event) => handlePush((e as CustomEvent).detail);
    window.addEventListener("yq-push-notification", onPush);
    const q = (window as any).__yqPushQueue as MessageEvent[] | undefined;
    if (q?.length) {
      const pending = q.splice(0, q.length);
      pending.forEach((e) => handlePush(e.data?.notification));
    }
    const reconcile = async () => {
      if (reconcileInFlight || !alive) return;
      reconcileInFlight = true;
      try {
        const r = await api<any>("/notifications/pending-popups/");
        if (alive) await acceptItems(r.items || []);
      } catch {
      } finally {
        reconcileInFlight = false;
      }
    };
    let source: EventSource | null = null;
    let fallbackTimer: number | undefined;
    let fallbackDelay = 30000;
    const connect = () => {
      if (!alive || document.visibilityState === "hidden" || source) return;
      const url = new URL(
        `${CONFIG.apiUrl.replace(/\/$/, "")}/notifications/events/`,
        window.location.origin,
      );
      source = new EventSource(url.toString(), { withCredentials: true });
      source.addEventListener("notification", (event: MessageEvent) => {
        try {
          const items = JSON.parse(event.data);
          if (Array.isArray(items)) void acceptItems(items);
        } catch {}
      });
      source.addEventListener("notifications-disabled", () => {
        source?.close();
        source = null;
      });
      source.addEventListener("auth-required", () => {
        source?.close();
        source = null;
      });
      source.onopen = () => {
        fallbackDelay = 30000;
      };
      source.onerror = () => {
        source?.close();
        source = null;
        void reconcile();
        if (fallbackTimer) window.clearTimeout(fallbackTimer);
        fallbackTimer = window.setTimeout(() => {
          fallbackDelay = Math.min(fallbackDelay * 2, 120000);
          connect();
        }, fallbackDelay);
      };
    };
    // SSE replaces the 3-second client poll. A slow fallback reconciliation protects
    // deployments where streaming is not supported by the proxy/server. Start it
    // after primary page content has loaded so it does not compete for the first paint.
    const startLive = () => {
      if (!alive) return;
      void reconcile();
      connect();
    };
    let cancelInitial = onIdle(startLive, 900);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        cancelInitial();
        cancelInitial = () => {};
        if (!source) connect();
        void reconcile();
      } else {
        source?.close();
        source = null;
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    const slowFallback = window.setInterval(() => {
      if (document.visibilityState === "visible" && !source) void reconcile();
    }, 60000);
    return () => {
      alive = false;
      cancelInitial();
      source?.close();
      if (fallbackTimer) window.clearTimeout(fallbackTimer);
      window.clearInterval(slowFallback);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("yq-push-notification", onPush);
    };
  }, [role]);
  return null;
}

function decodePushKey(base64: string) {
  const pad = "=".repeat((4 - (base64.length % 4)) % 4);
  const raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}
function PushRegistration({ auth }: { auth: User }) {
  useEffect(() => {
    let alive = true;
    const sync = async () => {
      if (
        !alive ||
        !("Notification" in window) ||
        !("serviceWorker" in navigator) ||
        !("PushManager" in window)
      )
        return;
      if (
        Notification.permission !== "granted" ||
        localStorage.getItem("yq_notifications_opted_out") === "1"
      )
        return;
      try {
        const server = await api<any>("/settings/notifications/");
        if (!server.pushConfigured || !server.optIn) return;
        const reg = await navigator.serviceWorker.ready;
        let sub = await reg.pushManager.getSubscription();
        if (!sub) {
          const key = (await api<any>("/notifications/config/")).publicKey;
          if (!key) return;
          sub = await reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: decodePushKey(key),
          });
        }
        if (alive) {
          await api("/notifications/push/", {
            method: "POST",
            body: JSON.stringify({ subscription: sub.toJSON() }),
          });
          if (!server.pushOptIn)
            await api("/settings/notifications/", {
              method: "POST",
              body: JSON.stringify({ optIn: true, pushOptIn: true }),
            });
        }
      } catch {}
    };
    let cancelInitial = onIdle(() => void sync(), 1500);
    const syncNow = () => {
      cancelInitial();
      cancelInitial = () => {};
      void sync();
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") syncNow();
    };
    const onPageShow = () => syncNow();
    window.addEventListener("pageshow", onPageShow);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      alive = false;
      cancelInitial();
      window.removeEventListener("pageshow", onPageShow);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [auth.username, auth.role]);
  return null;
}

const navByRole: Record<
  User["role"],
  Array<[string, keyof typeof import("../../locales/en.json"), LucideIcon]>
> = {
  youth: [
    ["/", "home", Home],
    ["/games", "challenges", Gamepad2],
    // ["/skills", "skills", Target],
    ["/rewards", "rewards", Gift],
    ["/activity", "recentlyEarned", History],
    ["/points-qr", "pointsQr", QrCode],
    ["/profile", "profile", UserRound],
  ],
  worker: [
    ["/worker", "overview", Home],
    ["/worker/points", "assignPoints", ClipboardCheck],
    ["/behaviour", "behaviourManagement", Users],
    ["/worker/games", "games", Gamepad2],
    ["/worker/scratch-cards", "scratchCards", Gift],
    ["/worker/accounts", "accounts", Users],
    ["/groups", "groups", Users],
    ["/worker/skills", "skills", Target],
    ["/worker/map-event", "publicDisplay", MapPinned],
    ["/help", "help", HelpCircle],
  ],
  admin: [
    ["/admin", "overview", Home],
    ["/worker/points", "assignPoints", ClipboardCheck],
    ["/behaviour", "behaviourManagement", Users],
    ["/admin/stats", "stats", BarChart3],
    ["/admin/people", "accountsAndGroups", Users],
    ["/admin/control-surfaces", "controlSurfaces", SlidersHorizontal],
    ["/admin/instances", "programmeInstances", Building2],
    ["/admin/password-reset-qr", "passwordResetQr", QrCode],
    ["/help", "help", HelpCircle],
  ],
};

function ApprovalNavItem({
  href,
  labelKey,
  Icon,
  active,
  countKey = "total",
}: any) {
  const [count, setCount] = useState(0);
  const load = useCallback(() => {
    api<any>("/approvals/count/")
      .then((r) => setCount(Number(r?.[countKey] || 0)))
      .catch(() => {});
  }, [countKey]);
  useEffect(() => {
    let alive = true;
    const onChanged = () => {
      if (alive) load();
    };
    void load();
    window.addEventListener("yq-approval-changed", onChanged);
    window.addEventListener("yq-notification-received", onChanged);
    return () => {
      alive = false;
      window.removeEventListener("yq-approval-changed", onChanged);
      window.removeEventListener("yq-notification-received", onChanged);
    };
  }, [load]);
  return (
    <Link to={href} className={active ? "active" : ""}>
      <Icon size={19} />
      <span>{t(labelKey as any)}</span>
      {count > 0 && (
        <span
          className="nav-count"
          aria-label={`${count} items waiting for approval`}
        >
          {count > 99 ? "99+" : count}
        </span>
      )}
    </Link>
  );
}

export function Shell({
  auth,
  setAuth,
}: {
  auth: User | null;
  setAuth: (u: User | null) => void;
}) {
  const nav = useNavigate();
  const loc = useLocation();
  const { data: youthData, refresh: refreshYouthData } = useDashboardData(
    auth?.role === "youth",
  );
  const youthProfile = auth?.role === "youth" ? youthData?.profile : null;
  const [programmeOptions, setProgrammeOptions] = useState<any[]>([]);
  const [selectedProgrammeId, setSelectedProgrammeId] = useState<number | "">("");
  useEffect(() => {
    if (!auth && loc.pathname !== "/login")
      nav("/login", {
        replace: true,
        state: { from: loc.pathname + loc.search },
      });
  }, [auth, loc.pathname, nav]);
  const themeEditorOpen = loc.pathname === "/admin/theme";
  useEffect(() => {
    if (!auth || themeEditorOpen) return;
    let alive = true;
    // Theme Studio owns its local preview. Everywhere else, keep the shell
    // synchronized with the persisted programme theme across users/devices.
    // Login/auth already apply the initial theme, so defer the first poll and
    // avoid firing an extra request on every navigation.
    const syncSavedTheme = async () => {
      try {
        const x = await api<any>("/public/theme/");
        if (alive && x.themeConfig)
          applyTheme(x.themeConfig, x.theme || "meadow");
      } catch {
        // Retain the last known-good theme during temporary network failures.
      }
    };
    const initial = window.setTimeout(() => {
      if (document.visibilityState !== "hidden") void syncSavedTheme();
    }, 3000);
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "hidden") void syncSavedTheme();
    }, 30000);
    return () => {
      alive = false;
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [auth?.role, themeEditorOpen]);
  useEffect(() => {
    if (!auth || (auth.role !== "worker" && auth.role !== "admin" && auth.role !== "youth")) {
      setProgrammeOptions([]);
      setSelectedProgrammeId("");
      return;
    }
    let alive = true;
    const loadProgrammes = () => {
      api<any>("/admin/instances/")
        .then((response) => {
          if (!alive) return;
          const items = Array.isArray(response.items) ? response.items : [];
          setProgrammeOptions(items.filter((item: any) => item.active && item.status === "active"));
          setSelectedProgrammeId(response.currentId ? Number(response.currentId) : "");
        })
        .catch(() => {
          if (alive) setProgrammeOptions([]);
        });
    };
    let cancelInitial = onIdle(loadProgrammes, 1200);
    const onProgrammesChanged = () => {
      cancelInitial();
      cancelInitial = () => {};
      loadProgrammes();
    };
    window.addEventListener(
      "yq-programme-memberships-changed",
      onProgrammesChanged,
    );
    return () => {
      alive = false;
      cancelInitial();
      window.removeEventListener(
        "yq-programme-memberships-changed",
        onProgrammesChanged,
      );
    };
  }, [auth?.role]);
  useEffect(() => {
    if (auth?.role !== "youth") return;
    const onActivity = () => {
      void refreshYouthData();
    };
    window.addEventListener("yq-api-mutated", onActivity);
    window.addEventListener("yq-notification-received", onActivity);
    return () => {
      window.removeEventListener("yq-api-mutated", onActivity);
      window.removeEventListener("yq-notification-received", onActivity);
    };
  }, [auth?.role, refreshYouthData]);
  async function switchProgramme(programmeId: number) {
    if (!programmeId || programmeId === selectedProgrammeId) return;
    try {
      await api("/admin/instances/", {
        method: "POST",
        body: JSON.stringify({ action: "switch", programmeId }),
      });
      setSelectedProgrammeId(programmeId);
      window.location.reload();
    } catch (error) {
      window.dispatchEvent(new CustomEvent("yq-api-error", {
        detail: { message: error instanceof Error ? error.message : "Unable to switch programme", status: 400, path: loc.pathname },
      }));
    }
  }
  if (!auth) return null;
  if (auth.mustChangePassword && loc.pathname !== "/change-password") {
    nav("/change-password", { replace: true });
    return null;
  }
  const youthBadgeCounts: Record<string, number> = {
    "/games": Math.max(
      0,
      Number(
        youthData?.pendingGamesCount ??
          (Array.isArray(youthData?.challenges)
            ? youthData.challenges.filter(
                (item: any) =>
                  item?.status === "live" || item?.status === "upcoming",
              ).length
            : 0),
      ),
    ),
    "/rewards": Math.max(
      0,
      Number(
        youthData?.pendingRewardsCount ??
          (Array.isArray(youthData?.rewardCards)
            ? youthData.rewardCards.length
            : 0),
      ),
    ),
  };
  if (auth.role === "youth")
    return (
      <div className="app-shell role-youth">
        <OfflineBanner />
        <PushRegistration auth={auth} />
        <PhoneNotificationPrompt />
        <YouthAwardWatcher role="youth" />
        <aside className="sidebar youth-sidebar">
          <div className="logo">
            <span>YQ</span>
            <strong>{t("appName")}</strong>
          </div>
          <nav className="sidebar-nav">
            <div className="sidebar-nav-main">
              {navByRole.youth.map(([href, labelKey, Comp]) => {
                const badgeCount = youthBadgeCounts[href] || 0;
                return (
                  <Link
                    key={href}
                    className={
                      loc.pathname === href ||
                      (href === "/rewards" &&
                        loc.pathname.startsWith("/rewards"))
                        ? "active"
                        : ""
                    }
                    to={href}
                    onMouseEnter={() => preloadRoute(href, auth.role)}
                    onFocus={() => preloadRoute(href, auth.role)}
                  >
                    <Comp size={19} />
                    <span>{t(labelKey)}</span>
                    {badgeCount > 0 && (
                      <span
                        className="nav-count"
                        aria-label={`${badgeCount} pending ${
                          href === "/games" ? "games" : "rewards"
                        }`}
                      >
                        {badgeCount > 99 ? "99+" : badgeCount}
                      </span>
                    )}
                  </Link>
                );
              })}
            </div>
            <div className="sidebar-nav-utility">
              <Link
                className="mobile-nav-profile"
                to="/profile"
                onMouseEnter={() => preloadRoute("/profile", auth.role)}
                onFocus={() => preloadRoute("/profile", auth.role)}
              >
                <UserRound size={18} />
                <span>Profile</span>
              </Link>
              <Link
                className="mobile-nav-notification"
                to="/notifications/settings"
                onMouseEnter={() =>
                  preloadRoute("/notifications/settings", auth.role)
                }
                onFocus={() => preloadRoute("/notifications/settings", auth.role)}
              >
                <Bell size={18} />
                <span>Notifications</span>
              </Link>
              <button
                onClick={async () => {
                  await api("/auth/logout/", { method: "POST" });
                  setClientAuthenticated(false);
                  setAuth(null);
                  nav("/login", { replace: true });
                }}
              >
                <LogOut size={18} />
                <span>{t("logout")}</span>
              </button>
            </div>
          </nav>
        </aside>
        <main className="main youth-main">
          <header className="topbar youth-topbar">
            <CommandPalette role="youth" />
            <div>
              <nav className="shell-breadcrumb" aria-label="Breadcrumb">
                <span>Youth Quest</span>
                <b>›</b>
                <span>
                  {loc.pathname === "/"
                    ? "Home"
                    : loc.pathname.startsWith("/games")
                      ? "Games"
                      : loc.pathname.startsWith("/rewards")
                        ? "Rewards"
                        : loc.pathname.startsWith("/activity")
                          ? "Activity"
                          : loc.pathname.startsWith("/notifications")
                            ? "Notifications"
                            : "Profile"}
                </span>
              </nav>
              <h1>
                {loc.pathname === "/"
                  ? "Your quest"
                  : loc.pathname.startsWith("/games")
                    ? "Games"
                    : loc.pathname.startsWith("/rewards")
                      ? "Rewards"
                      : loc.pathname.startsWith("/activity")
                        ? "Activity"
                        : loc.pathname.startsWith("/notifications")
                          ? "Notifications"
                          : "Your profile"}
              </h1>
            </div>
            <div className="top-actions mobile-profile-notify">
              {programmeOptions.length > 1 && (
                <label className="shell-programme-selector">
                  <span>Programme</span>
                  <select aria-label="Select active programme" value={selectedProgrammeId} onChange={(event) => void switchProgramme(Number(event.target.value))}>
                    {programmeOptions.map((programme) => <option key={programme.id} value={programme.id}>{programme.name}</option>)}
                  </select>
                </label>
              )}
              <NotificationBell label={t("notifications")} />
              <Link
                className="profile-avatar-link"
                to="/profile"
                aria-label="Open profile"
              >
                <MilestoneAvatar
                  avatar={youthProfile?.avatar}
                  imageUrl={youthProfile?.avatarImageUrl}
                  tier={youthProfile?.milestoneTier}
                  color={youthProfile?.milestoneColor}
                  level={youthProfile?.level}
                  milestoneCount={Number(youthProfile?.milestoneNumber ?? 0)}
                  size="sm"
                />
              </Link>
            </div>
          </header>
          <Suspense
            fallback={
              <div className="page route-loading">
                <Loading />
              </div>
            }
          >
            <Routes>
            <Route path="/change-password" element={<ChangePassword />} />
            <Route path="/" element={<YouthDashboard />} />
            <Route path="/points-qr" element={<PointsQr />} />
            <Route path="/games" element={<Challenges />} />
            <Route path="/games/:assignmentId" element={<BenchmarkGame />} />
            <Route path="/rewards" element={<Rewards />} />
            <Route path="/skills" element={<Skills />} />
            <Route path="/drawings" element={<Drawings />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/profile" element={<Explorer />} />
            <Route
              path="/profile/notifications"
              element={<Navigate to="/notifications/settings" replace />}
            />
            <Route
              path="/notifications/settings"
              element={<NotificationSettings />}
            />
            <Route path="/notifications" element={<Notifications />} />
            <Route path="*" element={<ErrorPage kind="404" homePath="/" />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    );
  const role = auth.role as "worker" | "admin";
  const homePath = role === "worker" ? "/worker" : "/admin";
  const navItems = navByRole[role];
  const sectionLabel = role === "worker" ? t("fieldOps") : t("controlRoom");
  const heading =
    role === "worker" ? t("youthWorkerHub") : t("programmeControl");
  const showPublic = true;
  return (
    <div className={`app-shell role-${role}`}>
      <OfflineBanner />
      <PushRegistration auth={auth} />
      <YouthAwardWatcher role={role} />
      <aside className="sidebar">
        <div className="logo">
          <span>YQ</span>
          <strong>{t("appName")}</strong>
        </div>
        <nav className="sidebar-nav">
          <div className="sidebar-nav-main">
            {navItems.map(([href, labelKey, Comp]) =>
              href === "/worker/points" ||
              href === "/worker/scratch-cards" ? (
                <ApprovalNavItem
                  key={href}
                  href={href}
                  labelKey={labelKey}
                  Icon={Comp as LucideIcon}
                  active={loc.pathname === href}
                  countKey={
                    href === "/worker/scratch-cards"
                      ? "scratchPrizes"
                      : "total"
                  }
                />
              ) : (
                <Link
                  key={href}
                  className={loc.pathname === href ? "active" : ""}
                  to={href}
                  onMouseEnter={() => preloadRoute(href, role)}
                  onFocus={() => preloadRoute(href, role)}
                >
                  <Comp size={19} />
                  <span>{t(labelKey as any)}</span>
                </Link>
              ),
            )}
          </div>
          <div className="sidebar-nav-utility">
            {showPublic && (
              <Link className="mobile-nav-public" to="/public">
                <MapPinned size={18} />
                <span>{t("publicDisplay")}</span>
              </Link>
            )}
            <Link to="/notifications/settings">
              <Bell size={18} />
              <span>{t("notifications")}</span>
            </Link>
            <Link to={role === "worker" ? "/worker" : "/admin"}>
              <UserRound size={18} />
              <span>Profile</span>
            </Link>
            <button
              onClick={async () => {
                await api("/auth/logout/", { method: "POST" });
                setClientAuthenticated(false);
                setAuth(null);
                nav("/login", { replace: true });
              }}
            >
              <LogOut size={18} />
              <span>{t("logout")}</span>
            </button>
          </div>
        </nav>
      </aside>
      <main className="main">
        <header className="topbar">
          <CommandPalette role={role} />
          <div>
            <nav className="shell-breadcrumb" aria-label="Breadcrumb">
              <span>{sectionLabel}</span>
              <b>›</b>
              <span>
                {loc.pathname === "/"
                  ? heading
                  : loc.pathname
                      .replace(/^\//, "")
                      .split("/")
                      .filter(Boolean)
                      .map((x) =>
                        x
                          .replace(/[-_]/g, " ")
                          .replace(/\b\w/g, (c) => c.toUpperCase()),
                      )
                      .join(" › ")}
              </span>
            </nav>
            <h1>{heading}</h1>
          </div>
          <div className="top-actions">
            {programmeOptions.length > 1 && (
              <label className="shell-programme-selector">
                <span>Programme</span>
                <select
                  aria-label="Select active programme"
                  value={selectedProgrammeId}
                  onChange={(event) => void switchProgramme(Number(event.target.value))}
                >
                  {programmeOptions.map((programme) => (
                    <option key={programme.id} value={programme.id}>{programme.name}</option>
                  ))}
                </select>
              </label>
            )}
            {showPublic && (
              <Link className="public-nav" to="/public">
                <MapPinned size={17} />
                {t("publicDisplay")}
              </Link>
            )}
            <div className="mobile-profile-notify">
              <NotificationBell label={t("notifications")} />
              <Link
                className="profile-avatar-link"
                to={role === "worker" ? "/worker" : "/admin"}
                aria-label="Open profile"
              >
                <MilestoneAvatar
                  avatar={role === "worker" ? "alex" : "ben"}
                  tier={role}
                  level={1}
                  showLevel={false}
                  size="sm"
                />
              </Link>
            </div>
            <PwaInstallPrompt />
          </div>
        </header>
        <Suspense
          fallback={
            <div className="page route-loading">
              <Loading />
            </div>
          }
        >
          <Routes>
          <Route path="/change-password" element={<ChangePassword />} />
          <Route
            path="/"
            element={role === "worker" ? <Worker /> : <Admin />}
          />
          <Route path="/challenges" element={<Challenges />} />
          <Route
            path="/notifications/settings"
            element={<NotificationSettings />}
          />
          <Route path="/games/:assignmentId" element={<BenchmarkGame />} />
          <Route path="/skills" element={<Skills />} />
          <Route path="/rewards" element={<Rewards />} />
          <Route path="/drawings" element={<Drawings />} />
          <Route path="/worker" element={<Worker />} />
          <Route path="/attendance" element={<Attendance />} />
          <Route path="/groups" element={<Groups />} />
          <Route
            path="/participants"
            element={<Navigate to="/worker/accounts" replace />}
          />
          <Route
            path="/worker/points"
            element={<PointsApproval role={role} />}
          />
          <Route path="/worker/scratch-cards" element={<RewardsConfig />} />
          <Route
            path="/worker/rewards"
            element={<Navigate to="/worker/scratch-cards" replace />}
          />
          <Route path="/worker/map-event" element={<MapEvent />} />
          <Route path="/worker/skills" element={<SkillsConfig />} />
          <Route path="/worker/accounts" element={<Accounts role="worker" />} />
          <Route path="/worker/games" element={<GameEditor />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/admin/stats" element={<AdminStats />} />
          <Route path="/behaviour" element={<BehaviourPage />} />
          <Route path="/admin/control-surfaces" element={<ControlSurfaces />} />
          <Route path="/admin/instances" element={<ProgrammeInstances />} />
          <Route path="/admin/people" element={<PeopleGroups />} />
          <Route path="/admin/config" element={<AdminConfig />} />
          <Route path="/admin/theme" element={<ThemeEditor />} />
          <Route path="/admin/games" element={<GameEditor />} />
          <Route path="/admin/accounts" element={<Accounts role="admin" />} />
          <Route
            path="/admin/password-reset-qr"
            element={<PasswordResetQr />}
          />
          <Route
            path="/admin/notification-sounds"
            element={<NotificationSounds />}
          />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/help" element={<Guide auth={auth} />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/cookies" element={<Cookies />} />
          <Route path="/admin/map-event" element={<MapEvent />} />
          <Route path="/admin/scratch-cards" element={<RewardsConfig />} />
          <Route
            path="/admin/rewards"
            element={<Navigate to="/admin/scratch-cards" replace />}
          />
          <Route path="/admin/skills" element={<SkillsConfig />} />
          <Route
            path="*"
            element={<ErrorPage kind="404" homePath={homePath} />}
          />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}
