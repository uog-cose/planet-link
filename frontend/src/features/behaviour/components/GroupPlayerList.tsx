import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  History,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
import { Button, Card, EmptyState } from "../../../components/ui";
import { groupPlayers } from "../actions";
import type { BehaviourMeta, PlayerRow } from "../types";
import { CardIssueModal } from "./CardIssueModal";
import { PlayerTimelineModal } from "./PlayerTimelineModal";
import { StatusPill } from "./StatusPill";
import { SearchableSelect } from "./SearchableSelect";

interface Props {
  groupId: number;
  meta: BehaviourMeta;
  onBack: () => void;
}

export function GroupPlayerList({ groupId, meta, onBack }: Props) {
  const [players, setPlayers] = useState<PlayerRow[]>([]);
  const [groupName, setGroupName] = useState("");
  const [programmeName, setProgrammeName] = useState("");
  const [playerFilter, setPlayerFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [levelFilter, setLevelFilter] = useState("");
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [cardOpen, setCardOpen] = useState(false);
  const [cardTarget, setCardTarget] = useState<PlayerRow | null>(null);
  const [timelineTarget, setTimelineTarget] = useState<{
    id: number;
    gamertag: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    groupPlayers(groupId, {
      status: statusFilter,
      level: levelFilter ? Number(levelFilter) : undefined,
    })
      .then((result) => {
        if (cancelled) return;
        setPlayers(result.items);
        setGroupName(result.group.name);
        setProgrammeName(result.group.programmeName);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load players");
        setPlayers([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [groupId, statusFilter, levelFilter, tick]);

  const visiblePlayers = useMemo(
    () =>
      playerFilter
        ? players.filter((player) => String(player.id) === playerFilter)
        : players,
    [players, playerFilter],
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
    levelFilter !== "";

  const clearFilters = () => {
    setPlayerFilter("");
    setStatusFilter("all");
    setLevelFilter("");
  };

  const openCard = (player: PlayerRow | null) => {
    setCardTarget(player);
    setCardOpen(true);
  };

  return (
    <div className="behaviour-group-view">
      <div className="behaviour-toolbar">
        <div className="behaviour-toolbar-left">
          <Button
            variant="secondary"
            icon={ChevronLeft}
            className="behaviour-back-btn"
            onClick={onBack}
          >
            Groups
          </Button>
          <div className="behaviour-group-heading">
            <h3 className="behaviour-group-title">{groupName || "Group"}</h3>
            <span className="behaviour-muted">{programmeName}</span>
          </div>
        </div>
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
        <p className="behaviour-hint">Loading players…</p>
      ) : visiblePlayers.length === 0 ? (
        <EmptyState
          title="No players found"
          body={
            hasFilters
              ? "Adjust the search or filters."
              : "No young people are in this group yet."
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
        lockedGroup={
          groupName ? { id: groupId, name: groupName } : null
        }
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
