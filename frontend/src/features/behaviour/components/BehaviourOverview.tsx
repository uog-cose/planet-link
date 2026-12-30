import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronRight,
  RefreshCw,
  Search,
  ShieldAlert,
  Users,
  type LucideIcon,
} from "lucide-react";
import { Button, Card, EmptyState } from "../../../components/ui";
import { groupsOverview } from "../actions";
import type { GroupOverviewItem, GroupsResponse } from "../types";

interface Props {
  role: "worker" | "admin";
  onOpenGroup: (groupId: number) => void;
}

function Stat({
  label,
  value,
  tone = "neutral",
  icon: Icon,
}: {
  label: string;
  value: number;
  tone?: "neutral" | "warning" | "danger";
  icon?: LucideIcon;
}) {
  return (
    <span className={`behaviour-stat ${tone}`}>
      {Icon && <Icon size={14} />}
      <strong>{value}</strong> {label}
    </span>
  );
}

export function BehaviourOverview({ role, onOpenGroup }: Props) {
  const [groups, setGroups] = useState<GroupOverviewItem[]>([]);
  const [currentDate, setCurrentDate] = useState("");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);

  const load = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    groupsOverview()
      .then((result: GroupsResponse) => {
        if (cancelled) return;
        setGroups(result.groups || []);
        setCurrentDate(result.currentDate || "");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load groups");
        setGroups([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return groups;
    return groups.filter((group) =>
      `${group.name} ${group.programmeName}`.toLowerCase().includes(term),
    );
  }, [groups, query]);

  const totals = useMemo(
    () =>
      filtered.reduce(
        (acc, group) => ({
          yellow: acc.yellow + group.overview.yellowCards,
          red: acc.red + group.overview.redCards,
          sessionLocked: acc.sessionLocked + group.overview.sessionLocked,
          restorativeLocked:
            acc.restorativeLocked + group.overview.restorativeLocked,
          outstanding: acc.outstanding + group.overview.outstandingRestorations,
        }),
        { yellow: 0, red: 0, sessionLocked: 0, restorativeLocked: 0, outstanding: 0 },
      ),
    [filtered],
  );

  return (
    <div className="behaviour-overview">
      <div className="behaviour-toolbar">
        <label className="behaviour-search-field">
          <Search size={16} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search groups…"
            aria-label="Search groups"
          />
        </label>
        <div className="behaviour-toolbar-actions">
          <Button
            variant="secondary"
            icon={RefreshCw}
            className="behaviour-icon-btn"
            aria-label="Refresh"
            title="Refresh"
            onClick={load}
          />
        </div>
      </div>

      {!loading && filtered.length > 0 && (
        <div className="behaviour-stat-row">
          <Stat label="yellow" value={totals.yellow} tone="warning" icon={AlertTriangle} />
          <Stat label="red" value={totals.red} tone="danger" icon={ShieldAlert} />
          <Stat label="session locked" value={totals.sessionLocked} />
          <Stat label="restorative locked" value={totals.restorativeLocked} />
          <Stat label="outstanding 1-to-1s" value={totals.outstanding} />
        </div>
      )}

      {error && <p className="behaviour-error">{error}</p>}

      {loading && groups.length === 0 ? (
        <p className="behaviour-hint">Loading groups…</p>
      ) : groups.length === 0 ? (
        <EmptyState
          icon={Users}
          title={role === "admin" ? "No groups in this programme" : "No groups in this instance"}
          body="Create groups in programme control first."
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={Search}
          title="No groups found"
          body="Try a different search."
        />
      ) : (
        <div className="behaviour-group-grid">
          {filtered.map((group) => (
            <Card key={group.id} className="behaviour-group-card">
              <div className="behaviour-group-card-head">
                <div>
                  <h3>{group.name}</h3>
                  <span className="behaviour-muted">
                    {group.programmeName} · {group.memberCount} members
                  </span>
                </div>
                <Button
                  variant="secondary"
                  icon={ChevronRight}
                  onClick={() => onOpenGroup(group.id)}
                >
                  Open
                </Button>
              </div>
              <div className="behaviour-stat-grid">
                <Stat
                  label="yellow"
                  value={group.overview.yellowCards}
                  tone="warning"
                  icon={AlertTriangle}
                />
                <Stat
                  label="red"
                  value={group.overview.redCards}
                  tone="danger"
                  icon={ShieldAlert}
                />
                <Stat
                  label="session locked"
                  value={group.overview.sessionLocked}
                />
                <Stat
                  label="restorative locked"
                  value={group.overview.restorativeLocked}
                />
                <Stat
                  label="outstanding 1-to-1s"
                  value={group.overview.outstandingRestorations}
                />
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
