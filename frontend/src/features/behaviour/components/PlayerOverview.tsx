import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  History,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { Button, Card, EmptyState } from "../../../components/ui";
import { playersOverview } from "../actions";
import type { BehaviourMeta, PlayerOverviewItem } from "../types";
import { CardIssueModal } from "./CardIssueModal";
import { PlayerTimelineModal } from "./PlayerTimelineModal";
import { SearchableSelect } from "./SearchableSelect";
import { StatusPill } from "./StatusPill";

interface Props {
  meta: BehaviourMeta;
}

export function PlayerOverview({ meta }: Props) {
  const [players, setPlayers] = useState<PlayerOverviewItem[]>([]);
  const [playerFilter, setPlayerFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [levelFilter, setLevelFilter] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  const [groupOptions, setGroupOptions] = useState<
    { value: string; label: string; hint?: string }[]
  >([]);
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [cardOpen, setCardOpen] = useState(false);
  const [cardTarget, setCardTarget] = useState<PlayerOverviewItem | null>(null);
  const [timelineTarget, setTimelineTarget] = useState<{
    id: number;
    gamertag: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    playersOverview({
      status: statusFilter,
      level: levelFilter ? Number(levelFilter) : undefined,
    })
      .then((result) => {
        if (cancelled) return;
        setPlayers(result.items || []);
        setGroupOptions((current) => {
          const map = new Map(
            current.map((option) => [option.value, option]),
          );
          for (const player of result.items || []) {
            for (const group of player.groups) {
              if (!map.has(String(group.id))) {
                map.set(String(group.id), {
                  value: String(group.id),
                  label: group.name,
                  hint: group.programmeName,
                });
              }
            }
          }
          return [...map.values()].sort((a, b) =>
            a.label.localeCompare(b.label),
          );
        });
      })
      .catch((err) => {
        if (cancelled) return;
        setError(
          err instanceof Error ? err.message : "Unable to load young people",
        );
        setPlayers([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter, levelFilter, tick]);

  const visiblePlayers = useMemo(
    () =>
      players.filter((player) => {
        if (playerFilter && String(player.id) !== playerFilter) return false;
        if (groupFilter && !player.groups.some((group) => String(group.id) === groupFilter)) return false;
        return true;
      }),
    [players, groupFilter, playerFilter],
  );

  const playerOptions = useMemo(
    () =>
      players.map((player) => ({
        value: String(player.id),
        label: player.gamertag,
        hint: player.username || "",
      })),
    [players],
  );

  const hasFilters =
    playerFilter !== "" ||
    statusFilter !== "all" ||
    levelFilter !== "" ||
    groupFilter !== "";

  const clearFilters = () => {
    setPlayerFilter("");
    setStatusFilter("all");
    setLevelFilter("");
    setGroupFilter("");
  };

  const openCard = (player: PlayerOverviewItem | null) => {
    setCardTarget(player);
    setCardOpen(true);
  };

  return (
    <div className="behaviour-overview">
      <div className="behaviour-toolbar">
        <div className="behaviour-toolbar-actions">
          <Button
            variant="secondary"
            icon={RefreshCw}
            className="behaviour-icon-btn"
            aria-label="Refresh"
            title="Refresh"
            onClick={() => setTick((value) => value + 1)}
          />
        </div>
      </div>

      <div className="behaviour-filter-bar" aria-label="Player filters">
        <div className="behaviour-filter-field">
          <span>Gamertag</span>
          <SearchableSelect
            options={playerOptions}
            value={playerFilter}
            clearable
            ariaLabel="Filter by gamertag"
            placeholder="All gamertags"
            searchPlaceholder="Search gamertags…"
            onChange={setPlayerFilter}
          />
        </div>
        <div className="behaviour-filter-field">
          <span>Group</span>
          <SearchableSelect
            options={groupOptions}
            value={groupFilter}
            clearable
            ariaLabel="Filter by group"
            placeholder="All groups"
            searchPlaceholder="Search groups…"
            onChange={setGroupFilter}
          />
        </div>
        <div className="behaviour-filter-field">
          <span>Account status</span>
          <SearchableSelect
            options={[
              { value: "all", label: "All statuses" },
              { value: "clear", label: "Clear" },
              { value: "restricted", label: "Restricted" },
            ]}
            value={statusFilter}
            ariaLabel="Status filter"
            placeholder="All statuses"
            onChange={setStatusFilter}
          />
        </div>
        <div className="behaviour-filter-field">
          <span>Level</span>
          <SearchableSelect
            options={[
              { value: "1", label: "L1" },
              { value: "2", label: "L2" },
              { value: "3", label: "L3" },
              { value: "4", label: "L4" },
            ]}
            value={levelFilter}
            clearable
            ariaLabel="Level filter"
            placeholder="All levels"
            onChange={setLevelFilter}
          />
        </div>
        {hasFilters && (
          <Button
            variant="ghost"
            icon={X}
            className="behaviour-clear-btn"
            onClick={clearFilters}
          >
            Clear filters
          </Button>
        )}
      </div>

      {error && <p className="behaviour-error">{error}</p>}

      {loading && players.length === 0 ? (
        <p className="behaviour-hint">Loading young people…</p>
      ) : visiblePlayers.length === 0 ? (
        <EmptyState
          icon={Search}
          title="No young people found"
          body={
            hasFilters
              ? "Adjust the search or filters."
              : "No young people are in this instance yet."
          }
        />
      ) : (
        <div className="behaviour-player-grid">
          {visiblePlayers.map((player) => (
            <Card key={player.id} className="behaviour-player-card">
              <div className="behaviour-player-head">
                <strong className="behaviour-player-name">
                  {player.gamertag}
                </strong>
                <StatusPill status={player.status} />
              </div>

              <div className="behaviour-player-meta">
                <span
                  className={`behaviour-badge ${
                    player.yellowCount > 0 ? "warning" : "neutral"
                  }`}
                >
                  <AlertTriangle size={13} /> Yellows today:{" "}
                  {player.yellowCount}
                </span>
                <span className="behaviour-badge neutral">
                  Streak {player.streak} · {player.multiplier}×
                </span>
                {player.restrictionLabels.map((label) => (
                  <span key={label} className="behaviour-badge danger">
                    {label}
                  </span>
                ))}
              </div>

              {player.groups.length > 0 && (
                <span className="behaviour-muted">
                  Groups: {player.groups.map((group) => group.name).join(", ")}
                </span>
              )}

              <div className="behaviour-player-actions">
                <Button
                  icon={ShieldAlert}
                  onClick={() => openCard(player)}
                >
                  Give card
                </Button>
                <Button
                  variant="secondary"
                  icon={History}
                  onClick={() =>
                    setTimelineTarget({
                      id: player.id,
                      gamertag: player.gamertag,
                    })
                  }
                >
                  Timeline
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <CardIssueModal
        open={cardOpen}
        meta={meta}
        initialPlayer={cardTarget}
        onClose={() => setCardOpen(false)}
        onIssued={() => setTick((value) => value + 1)}
      />

      <PlayerTimelineModal
        open={!!timelineTarget}
        playerId={timelineTarget?.id || null}
        gamertag={timelineTarget?.gamertag}
        onClose={() => setTimelineTarget(null)}
        onChanged={() => setTick((value) => value + 1)}
      />
    </div>
  );
}
