import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  BarChart3,
  CheckCircle2,
  ShieldAlert,
  UserRound,
  Users,
} from "lucide-react";
import { t } from "../../i18n";
import { useToast } from "../../components/ToastProvider";
import { getMeta } from "./actions";
import type { BehaviourMeta, StaffRole } from "./types";
import { BehaviourOverview } from "./components/BehaviourOverview";
import { PlayerOverview } from "./components/PlayerOverview";
import { GroupPlayerList } from "./components/GroupPlayerList";
import { RestorationPanel } from "./components/RestorationPanel";
import { IncidentFeed } from "./components/IncidentFeed";
import { AdminBehaviourPanel } from "./components/AdminBehaviourPanel";
import "./behaviour.css";
import "./behaviour-modals.css";

type Tab = "players" | "groups" | "restorations" | "incidents" | "admin";

export function BehaviourPage() {
  const { show } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [meta, setMeta] = useState<BehaviourMeta | null>(null);
  const [role, setRole] = useState<StaffRole>("worker");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [metaTick, setMetaTick] = useState(0);

  const tabParam = searchParams.get("tab");
  const tab: Tab =
    tabParam === "groups" ||
    tabParam === "restorations" ||
    tabParam === "incidents" ||
    tabParam === "admin"
      ? tabParam
      : "players";
  const groupParam = searchParams.get("group");
  const groupId = groupParam && /^\d+$/.test(groupParam) ? Number(groupParam) : null;

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    getMeta()
      .then((result) => {
        if (cancelled) return;
        setMeta(result);
        setRole(result.role);
      })
      .catch((err) => {
        if (cancelled) return;
        const message = err instanceof Error ? err.message : "Unable to load behaviour settings";
        setError(message);
        show(message, "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [metaTick]);

  const selectTab = (next: Tab) => {
    if (next === "admin" && role !== "admin") return;
    if (next === "players") {
      setSearchParams({}, { replace: true });
      return;
    }
    setSearchParams({ tab: next }, { replace: true });
  };

  const openGroup = (id: number) => {
    setSearchParams({ tab: "groups", group: String(id) }, { replace: true });
  };

  const backToGroups = () => {
    setSearchParams({ tab: "groups" }, { replace: true });
  };

  const tabs: { id: Tab; label: string; adminOnly?: boolean }[] = [
    { id: "players", label: "Young people" },
    { id: "groups", label: "Groups" },
    { id: "restorations", label: "1-to-1s" },
    { id: "incidents", label: "Incidents" },
    { id: "admin", label: "Admin", adminOnly: true },
  ];

  return (
    <div className="page behaviour-page">
      <div className="page-title behaviour-header">
        <div>
          <span className="eyebrow">{t("behaviourManagement").toUpperCase()}</span>
          <h2>{t("behaviourManagement")}</h2>
          <p>{t("behaviourManagementHelp")}</p>
        </div>
        <span className="behaviour-header-icon" aria-hidden="true">
          <ShieldAlert size={26} />
        </span>
      </div>

      <div className="behaviour-tabs" role="tablist" aria-label="Behaviour sections">
        {tabs
          .filter((row) => !row.adminOnly || role === "admin")
          .map((row) => (
            <button
              key={row.id}
              type="button"
              role="tab"
              aria-selected={tab === row.id}
              className={`behaviour-tab ${tab === row.id ? "active" : ""}`}
              onClick={() => selectTab(row.id)}
            >
              {row.id === "players" ? <UserRound size={15} /> : null}
              {row.id === "groups" ? <Users size={15} /> : null}
              {row.id === "restorations" ? <CheckCircle2 size={15} /> : null}
              {row.id === "incidents" ? <ShieldAlert size={15} /> : null}
              {row.id === "admin" ? <BarChart3 size={15} /> : null}
              {row.label}
            </button>
          ))}
      </div>

      {error && !meta ? (
        <div className="behaviour-error-box">
          <p className="behaviour-error">{error}</p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setMetaTick((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      ) : loading && !meta ? (
        <p className="behaviour-hint">Loading behaviour management…</p>
      ) : meta ? (
        groupId && tab === "groups" ? (
          <GroupPlayerList groupId={groupId} meta={meta} onBack={backToGroups} />
        ) : tab === "players" ? (
          <PlayerOverview meta={meta} />
        ) : tab === "groups" ? (
          <BehaviourOverview role={role} onOpenGroup={openGroup} />
        ) : tab === "restorations" ? (
          <RestorationPanel />
        ) : tab === "incidents" ? (
          <IncidentFeed role={role} />
        ) : role === "admin" ? (
          <AdminBehaviourPanel />
        ) : null
      ) : null}
    </div>
  );
}
