import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  ChevronUp,
  Clock,
  Clock3,
  Gamepad2,
  LoaderCircle,
  LockKeyhole,
  Play,
  RotateCcw,
  Search,
  Trophy,
  Flag,
} from "lucide-react";
import { api } from "../../api";
import { useLiveDashboard } from "../../hooks/useLiveDashboard";
import { Button, Card, Pill } from "../../components/ui";
import { EmptyCard } from "../../components/EmptyCard";
import { QuestArt } from "../../components/QuestArt";
import { GameSession } from "./BenchmarkGame";

function gameArtKind(c: any) {
  if (c.kind === "drawing") return "drawing";
  if (c.gameType === "reaction") return "reaction";
  if (c.gameType === "sequence") return "sequence";
  if (c.gameType === "visual_memory") return "visual";
  if (c.gameType === "typing") return "typing";
  return "games";
}

function Countdown({ until }: { until?: string | null }) {
  const [r, setR] = useState("");
  useEffect(() => {
    const f = () => {
      if (!until) {
        setR("");
        return;
      }
      const n = Math.max(0, new Date(until).getTime() - Date.now());
      const d = Math.floor(n / 86400000),
        h = Math.floor((n % 86400000) / 3600000),
        m = Math.floor((n % 3600000) / 60000);
      const seconds = Math.ceil(n / 1000);
      setR(
        d
          ? `${d}d ${h}h ${m}m`
          : h
            ? `${h}h ${m}m`
            : seconds < 60
              ? "<1m"
              : `${Math.ceil(seconds / 60)}m`,
      );
    };
    f();
    const i = setInterval(f, 1000);
    return () => clearInterval(i);
  }, [until]);
  return r ? <Pill icon={Clock}>{r}</Pill> : null;
}

function formatGameDate(value?: string | null) {
  if (!value) return "";
  return new Date(value).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function Challenges() {
  const [items, setItems] = useState<any[]>([]),
    [query, setQuery] = useState(""),
    [filter, setFilter] = useState("all");
  const [gamesLoading, setGamesLoading] = useState(true);
  const [gamesError, setGamesError] = useState("");
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const load = useCallback(() => {
    setGamesError("");
    return api<any>("/challenges/")
      .then((x) => {
        setItems(Array.isArray(x.items) ? x.items : []);
        setGamesError("");
      })
      .catch((e) => {
        setItems([]);
        setGamesError(
          e instanceof Error
            ? e.message
            : "Could not load your games. Please try again.",
        );
      })
      .finally(() => setGamesLoading(false));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useLiveDashboard("dashboard", () => {
    void load();
  });

  const retryGames = () => {
    setGamesLoading(true);
    void load();
  };

  const finishGame = useCallback(
    (assignmentId: number) => {
      // Use the API to finish the game assignment
      api<any>("/games/finish/", {
        method: "POST",
        body: JSON.stringify({ assignmentId }),
      })
        .then(() => void load())
        .catch((e) => setGamesError((e as Error).message));
    },
    [load],
  );

  const updateItem = useCallback(
    (assignmentId: number, patch: Record<string, unknown>) => {
      setItems((prev) =>
        prev.map((item) =>
          item.assignmentId === assignmentId ? { ...item, ...patch } : item,
        ),
      );
    },
    [],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rank: any = { live: 0, upcoming: 1, completed: 2, unavailable: 3 };
    return items
      .filter(
        (c) =>
          c.status !== "unavailable" &&
          (filter === "all" || c.status === filter) &&
          (!q ||
            `${c.title} ${c.description || ""} ${c.gameType || c.shape || ""}`
              .toLowerCase()
              .includes(q)),
      )
      .sort(
        (a, b) =>
          (rank[a.status] ?? 9) - (rank[b.status] ?? 9) ||
          String(a.title).localeCompare(String(b.title)),
      );
  }, [items, query, filter]);

  const visibleItems = useMemo(
    () => items.filter((c) => c.status !== "unavailable"),
    [items],
  );
  const counts = useMemo(
    () =>
      visibleItems.reduce(
        (a, c) => {
          a[c.status] = (a[c.status] || 0) + 1;
          return a;
        },
        { all: visibleItems.length } as Record<string, number>,
      ),
    [visibleItems],
  );

  return (
    <div className="page games-page">
      <div className="page-title">
        <div>
          <span className="eyebrow">YOUR GAMES</span>
          <h2>Games</h2>
        </div>
        <Gamepad2 size={34} />
      </div>

      <Card className="games-toolbar">
        <label className="games-search">
          <Search size={17} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search games…"
            aria-label="Search games"
          />
        </label>
        <div className="games-filters" role="group" aria-label="Filter games">
          {["all", "live", "upcoming", "completed"].map((k) => (
            <button
              type="button"
              key={k}
              className={filter === k ? "active" : ""}
              onClick={() => setFilter(k)}
            >
              {k === "all" ? "All" : k[0].toUpperCase() + k.slice(1)}{" "}
              <span>{counts[k] || 0}</span>
            </button>
          ))}
        </div>
      </Card>
      <div className="games-list-meta">
        <span>
          {filtered.length} of {visibleItems.length} games
        </span>
      </div>

      {gamesLoading ? (
        <Card className="games-panel-state" role="status">
          <LoaderCircle size={22} className="games-spin" />
          <strong>Loading games…</strong>
        </Card>
      ) : gamesError ? (
            <EmptyCard
              icon={Gamepad2}
              title="Games unavailable"
              body={gamesError}
              action={
                <button
                  type="button"
                  className="games-retry-button"
                  onClick={retryGames}
                >
                  Try again
                </button>
              }
            />
          ) : filtered.length ? (
            <div className="challenge-list">
              {filtered.map((c) => {
                const typeLabel = String(
                  c.gameType || c.shape || "challenge",
                ).replace(/_/g, " ");
                const destination = `/drawings?assignmentId=${c.assignmentId}`;
                const deadline = c.due_at || c.endAt;
                const deadlinePassed = deadline
                  ? new Date(deadline).getTime() < Date.now()
                  : false;
                const isEnded = c.status === "expired" || deadlinePassed;
                const roundsLeft =
                  typeof c.attemptsRemaining === "number"
                    ? c.attemptsRemaining
                    : null;
                const attemptsUsed = Number(c.attemptsUsed ?? 0);
                const isExpanded = expandedId === c.assignmentId;
                const toggle = () =>
                  setExpandedId((current) =>
                    current === c.assignmentId ? null : c.assignmentId,
                  );
                return (
                  <div
                    key={c.id}
                    className={`game-card-shell ${isExpanded ? "is-expanded" : ""}`}
                  >
                    <Card
                      className={`challenge-row game-card lifecycle-${c.status} ${isExpanded ? "is-expanded" : ""}`}
                    >
                      <div
                        className="game-card-toggle"
                        role="button"
                        tabIndex={0}
                        aria-expanded={isExpanded}
                        aria-label={`${isExpanded ? "Collapse" : "Open"} ${c.title}`}
                        onClick={toggle}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            toggle();
                          }
                        }}
                      >
                        <div className="game-card-art">
                          {c.gameConfig?.art ? (
                            <img
                              src={c.gameConfig.art}
                              alt=""
                              loading="lazy"
                            />
                          ) : (
                            <QuestArt kind={gameArtKind(c)} alt="" />
                          )}
                        </div>
                        <div className="game-card-body">
                          <div className="game-card-tags">
                            <Pill>{typeLabel}</Pill>
                            {Number(c.xp_reward || 0) > 0 && (
                              <Pill icon={Trophy}>
                                Up to {Number(c.xp_reward)} XP
                              </Pill>
                            )}
                            {!isEnded && c.status === "upcoming" ? (
                              <Countdown until={c.startAt} />
                            ) : !isEnded && c.status === "live" ? (
                              <Countdown until={deadline || c.endAt} />
                            ) : null}
                          </div>
                          <h3>{c.title}</h3>
                          {c.description && <p>{c.description}</p>}
                          <div className="game-card-footer">
                            <div className="game-card-info">
                              {roundsLeft !== null &&
                                !isEnded &&
                                c.status !== "completed" &&
                                c.retries && (
                                  <span>
                                    {roundsLeft}/{c.retries}{" "}
                                    {c.kind === "drawing"
                                      ? "attempts"
                                      : "rounds"}{" "}
                                    left
                                  </span>
                                )}
                              {deadline && c.status !== "completed" && (
                                <span>
                                  {isEnded
                                    ? "Ended on"
                                    : c.due_at
                                      ? "Due"
                                      : "Ends"}{" "}
                                  {new Date(deadline).toLocaleDateString(
                                    undefined,
                                    {
                                      month: "short",
                                      day: "numeric",
                                    },
                                  )}
                                </span>
                              )}
                            </div>
                            <div className="challenge-action">
                              {c.status === "live" &&
                              !isEnded &&
                              (c.kind === "drawing" || c.gameType) ? (
                                <span className="button primary">
                                  {isExpanded ? (
                                    <ChevronUp size={17} />
                                  ) : (
                                    <Play size={17} />
                                  )}
                                  {isExpanded
                                    ? "Hide"
                                    : c.kind === "drawing"
                                      ? "Open"
                                      : "Play"}
                                </span>
                              ) : c.status === "completed" ? (
                                <Pill icon={CheckCircle2}>Completed</Pill>
                              ) : isEnded ? (
                                <Pill icon={Clock}>Ended</Pill>
                              ) : c.status === "upcoming" ? (
                                <Pill icon={Clock}>Coming up</Pill>
                              ) : (
                                <Pill icon={LockKeyhole}>Unavailable</Pill>
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                      {isExpanded && (
                        <div className="game-card-expand">
                          <div className="game-card-expand-body">
                            <p>{c.description || ""}</p>
                            {Number(c.xp_reward || 0) > 0 && (
                              <Pill icon={Trophy}>Up to {Number(c.xp_reward)} XP</Pill>
                            )}
                            {typeof c.attemptsRemaining === "number" &&
                              !isEnded &&
                              c.status !== "completed" && (
                                <Pill icon={RotateCcw}>
                                  {roundsLeft ?? ""} of {c.retries} round
                                  {c.retries === 1 ? "" : "s"} left
                                </Pill>
                              )}
                            {deadline && c.status !== "completed" && (
                              <Pill icon={Clock3}>
                                {isEnded
                                  ? "Ended on"
                                  : c.due_at
                                    ? "Due"
                                    : "Ends"}{" "}
                                {formatGameDate(deadline)}
                              </Pill>
                            )}
                          </div>
                          <div className="game-card-expand-actions">
                            {isEnded ? (
                              <Pill icon={Clock}>Ended</Pill>
                            ) : c.status === "completed" ? (
                              <Pill icon={CheckCircle2}>Completed</Pill>
                            ) : c.status === "live" &&
                              (c.kind !== "drawing" || attemptsUsed > 0) ? (
                              <>
                                <Button
                                  icon={Play}
                                  onClick={() => {
                                    try {
                                      window.sessionStorage.setItem(
                                        "yq_autostart_game",
                                        String(c.assignmentId),
                                      );
                                    } catch {
                                      // sessionStorage can be unavailable in private mode
                                    }
                                    load();
                                  }}
                                  >
                                  Play
                                </Button>
                                <Button
                                  variant="secondary"
                                  icon={Flag}
                                  onClick={() => finishGame(c.assignmentId)}
                                  >
                                  Finish game
                                </Button>
                              </>
                            ) : attemptsUsed > 0 && c.status === "live" ? (
                              <>
                                <Button
                                  icon={RotateCcw}
                                  onClick={() => {
                                    // Play again - reset attempts and start
                                    try {
                                      window.sessionStorage.removeItem("yq_autostart_game");
                                    } catch {}
                                    load();
                                  }}
                                  >
                                  Play again
                                </Button>
                                <Button
                                  variant="secondary"
                                  icon={Flag}
                                  onClick={() => finishGame(c.assignmentId)}
                                  >
                                  Finish game
                                </Button>
                              </>
                            ) : (
                              <Pill icon={LockKeyhole}>Unavailable</Pill>
                            )}
                          </div>
                        </div>
                      )}
                    </Card>
                  </div>
                );
              })}
            </div>
          ) : (
            <Card className="null-card games-empty">
              <span className="games-empty-icon" aria-hidden="true">
                <Gamepad2 size={22} />
              </span>
              <div>
                <strong>
                  {visibleItems.length
                    ? "No games match your search"
                    : "No games assigned yet"}
                </strong>
                <p>
                  {items.length
                    ? "Try another search or filter."
                    : "Your youth worker will add games here when they are ready."}
                </p>
              </div>
            </Card>
          )}
    </div>
  );
}
