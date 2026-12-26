import { useCallback, useEffect, useState } from "react";
import { Trophy } from "lucide-react";
import { api } from "../api";
import { Card } from "./ui";
import { avatarAsset } from "./QuestArt";

type LeaderboardRow = {
  rank: number;
  profileId?: number;
  gamertag?: string;
  avatar?: string | null;
  avatarImageUrl?: string | null;
  score?: number | null;
  scoreUnit?: string | null;
  isCurrent?: boolean;
};

function formatScore(score: unknown, unit?: string | null) {
  const value = Math.round(Number(score ?? 0) * 10) / 10;
  // Do not display "%" unit per flat-design leaderboard requirements;
  // show raw score number only.
  if (unit === "%") return String(value);
  if (unit === "level") return `Level ${value}`;
  return unit ? `${value} ${unit}` : String(value);
}

export function GameLeaderboard({
  gameId,
  refreshKey = 0,
}: {
  gameId: number | null | undefined;
  refreshKey?: number;
}) {
  const [items, setItems] = useState<LeaderboardRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    if (!gameId) {
      setItems([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    return api<any>(`/games/${gameId}/leaderboard/`)
      .then((x) => setItems(Array.isArray(x.items) ? x.items : []))
      .catch((e) => {
        setItems([]);
        setError(
          e instanceof Error ? e.message : "Could not load the leaderboard.",
        );
      })
      .finally(() => setLoading(false));
  }, [gameId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  return (
    <Card className="game-leaderboard-card">
      <div className="game-leaderboard-head">
        <h2>Leaderboard</h2>
        <Trophy size={18} aria-hidden="true" />
      </div>
      {loading && items.length === 0 ? (
        <div className="game-leaderboard-state" role="status">
          Loading…
        </div>
      ) : error ? (
        <div className="game-leaderboard-state is-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="games-retry-button"
            onClick={() => void load()}
          >
            Try again
          </button>
        </div>
      ) : items.length ? (
        <ol className="game-leaderboard-list">
          {items.map((entry) => (
            <li
              key={`${entry.profileId}-${entry.rank}`}
              className={`game-leaderboard-row ${entry.rank === 1 ? "is-leader" : ""} ${entry.isCurrent ? "is-me" : ""}`}
            >
              <span
                className="game-leaderboard-rank"
                aria-label={`Rank ${entry.rank}`}
              >
                {entry.rank === 1 ? (
                  <Trophy size={12} aria-hidden="true" />
                ) : (
                  entry.rank
                )}
              </span>
              <img
                className="game-leaderboard-avatar"
                src={entry.avatarImageUrl || avatarAsset(entry.avatar)}
                alt=""
                loading="lazy"
              />
              <strong className="game-leaderboard-name">
                {entry.gamertag || "Player"}
                {entry.isCurrent ? " (you)" : ""}
              </strong>
              <b className="game-leaderboard-score">
                {formatScore(entry.score, entry.scoreUnit)}
              </b>
            </li>
          ))}
        </ol>
      ) : (
        <div className="game-leaderboard-state">No scores yet</div>
      )}
    </Card>
  );
}
