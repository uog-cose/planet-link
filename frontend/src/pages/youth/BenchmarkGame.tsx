import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { flushOfflineQueue, queueWrite } from "../../offlineQueue";
import { Button, Card, Pill } from "../../components/ui";
import { celebrateAward } from "../../components/AwardCelebration";
import { GameAttemptBreakdown } from "../../components/GameAttemptBreakdown";
import { GameLeaderboard } from "../../components/GameLeaderboard";
import { GamePlayDialog } from "../../components/GamePlayDialog";
import {
  ArrowLeft,
  CheckCircle2,
  Clock3,
  Flag,
  Gamepad2,
  LoaderCircle,
  Play,
  RotateCcw,
  Send,
  Trophy,
} from "lucide-react";
import { generateUUID } from "../../utils/uuid";

const AUTO_START_KEY = "yq_autostart_game";

type Game = {
  id: number;
  title: string;
  description: string;
  kind: string;
  kindLabel?: string;
  xp_reward?: number;
  due_at?: string | null;
  gameType: string | null;
  assignmentId: number;
  scoreRanges: any[];
  startAt: string | null;
  endAt: string | null;
  attemptsUsed?: number | null;
  attemptsRemaining: number | null;
  retries: number;
  status: string;
  scoringPolicy?: "best" | "last";
};

function formatGameDate(value?: string | null) {
  if (!value) return "";
  return new Date(value).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

function gameTypeLabel(kind?: string | null) {
  return String(kind || "challenge").replace(/_/g, " ");
}
function useCountdown(until: string | null) {
  const [left, setLeft] = useState("");
  useEffect(() => {
    const tick = () => {
      if (!until) {
        setLeft("");
        return;
      }
      const ms = Math.max(0, new Date(until).getTime() - Date.now());
      const s = Math.ceil(ms / 1000);
      setLeft(`${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`);
    };
    tick();
    const id = setInterval(tick, 250);
    return () => clearInterval(id);
  }, [until]);
  return left;
}

type GameSessionProps = {
  game: Game;
  onGameChange?: (patch: Partial<Game>) => void;
  onRefresh?: () => void;
  onExit?: () => void;
  embedded?: boolean;
  autoStart?: boolean;
};

export function GameSession({
  game,
  onGameChange,
  onRefresh,
  onExit,
  embedded = false,
  autoStart = false,
}: GameSessionProps) {
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [leaderboardRefresh, setLeaderboardRefresh] = useState(0);
  const autoStartDone = useRef(false);

  const start = async () => {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const r = await api<any>("/games/start/", {
        method: "POST",
        body: JSON.stringify({
          gameId: game.id,
          assignmentId: game.assignmentId,
        }),
      });
      setAttempt({ ...r, startedAt: Date.now() });
      onGameChange?.({
        attemptsRemaining: Number(
          r.attemptsRemaining ?? game.attemptsRemaining ?? 0,
        ),
        status: "live",
      });
    } catch (e) {
      setError((e as Error).message);
      onRefresh?.();
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!autoStart || autoStartDone.current) return;
    autoStartDone.current = true;
    if (game.status !== "live") return;
    if (Number(game.attemptsRemaining ?? 0) <= 0) return;
    void start();
  }, [autoStart]);

  const finishResult = useCallback(
    (r: any) => {
      sessionStorage.setItem(
        "yq_suppress_reward_celebration_until",
        String(Date.now() + 7000),
      );
      const attemptXp = Number(r.attemptXp || 0);
      const bestXp = Number(r.bestXp ?? attemptXp);
      const final = Boolean(r.finalAttempt);
      const awardedXp = Number(r.xp || 0);
      celebrateAward({
        title: final
          ? awardedXp > 0
            ? `+${awardedXp} XP awarded`
            : "Game finished"
          : "Attempt recorded",
        body: final
          ? awardedXp > 0
            ? "Great work, your best score has been recorded."
            : "Your game has been finished."
          : `You scored ${attemptXp} XP this attempt. Best so far: ${bestXp} XP.`,
        kind: "game-score",
        pending: !final,
        performance: Number(r.selectedPerformance ?? r.performance ?? 0),
        xp: final ? awardedXp : attemptXp,
      });
      setResult(r);
      setAttempt(null);
      setLeaderboardRefresh((n) => n + 1);
      const nextRemaining = Number(
        r.attemptsRemaining ??
          Math.max(0, Number(game.attemptsRemaining ?? 1) - 1),
      );
      const patch: Partial<Game> = {
        attemptsRemaining: nextRemaining,
        scoringPolicy: r.scoringPolicy || game.scoringPolicy,
      };
      if (r.finalAttempt) patch.status = "completed";
      onGameChange?.(patch);
      onRefresh?.();
    },
    [game, onGameChange, onRefresh],
  );

  const retryPending = useCallback(async () => {
    if (!navigator.onLine) return;
    const r = await flushOfflineQueue();
    if (r.sent > 0) setError("");
    else if (r.pending > 0)
      setError(
        "Your completed game is safely saved on this device and will submit automatically when the connection returns.",
      );
  }, []);
  useEffect(() => {
    const on = () => {
      void retryPending();
    };
    window.addEventListener("online", on);
    return () => window.removeEventListener("online", on);
  }, [retryPending]);
  const finish = async (payload?: any) => {
    const hasAttemptResult = Boolean(payload && attempt);
    const path = hasAttemptResult ? "/games/submit/" : "/games/finish/";
    const request = hasAttemptResult
      ? {
          attemptId: attempt.attemptId,
          result: payload,
          durationMs: Date.now() - attempt.startedAt,
          finish: true,
        }
      : { assignmentId: game.assignmentId, gameId: game.id };
    const idempotencyKey = generateUUID();
    setBusy(true);
    setError("");
    try {
      const r = await api<any>(
        path,
        { method: "POST", body: JSON.stringify(request) },
        false,
        idempotencyKey,
      );
      finishResult(r);
    } catch (e) {
      if (
        !navigator.onLine ||
        !(e as any)?.status ||
        Number((e as any).status) >= 500
      ) {
        await queueWrite(path, request, idempotencyKey);
        setError(
          "Your finished game is safely saved on this device and will submit automatically when the connection returns.",
        );
      } else setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const submit = async (payload: any) => {
    if (!attempt) return;
    const request = {
      attemptId: attempt.attemptId,
      result: payload,
      durationMs: Date.now() - attempt.startedAt,
    };
    const idempotencyKey = generateUUID();
    setBusy(true);
    setError("");
    try {
      const r = await api<any>(
        "/games/submit/",
        { method: "POST", body: JSON.stringify(request) },
        false,
        idempotencyKey,
      );
      finishResult(r);
    } catch (e) {
      if (
        !navigator.onLine ||
        !(e as any)?.status ||
        Number((e as any).status) >= 500
      ) {
        await queueWrite("/games/submit/", request, idempotencyKey);
        setError(
          "Your completed game is safely saved on this device and will submit automatically when the connection returns. You can close Youth Quest and come back later.",
        );
      } else setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    void retryPending();
  }, [retryPending]);

  const baseProps: Props = {
    game,
    attempt,
    result,
    error,
    busy,
    start,
    submit,
    finish,
    back: onExit || (() => {}),
    embedded,
    leaderboardRefresh,
  };
  if (game.kind === "reaction") return <Reaction {...baseProps} />;
  if (game.kind === "sequence") return <Sequence {...baseProps} />;
  if (game.kind === "number_memory") return <NumberMemory {...baseProps} />;
  if (game.kind === "visual_memory") return <VisualMemory {...baseProps} />;
  if (game.kind === "typing") return <Typing {...baseProps} />;
  return (
    <div className={embedded ? "game-play-embedded" : "page"}>
      <Card>
        <h2>This game is not playable yet</h2>
        <p>{game.description}</p>
        {!embedded && (
          <Button icon={ArrowLeft} onClick={onExit}>
            Back to games
          </Button>
        )}
      </Card>
    </div>
  );
}
export function BenchmarkGame() {
  const { assignmentId } = useParams();
  const nav = useNavigate();
  const [game, setGame] = useState<Game | null>(null);
  const [gameLoading, setGameLoading] = useState(true);
  const [error, setError] = useState("");
  const [autoStart, setAutoStart] = useState(false);
  const autoKeyChecked = useRef(false);

  useEffect(() => {
    autoKeyChecked.current = false;
    setAutoStart(false);
    setGameLoading(true);
    setError("");
    api<any>("/challenges/")
      .then((x) =>
        setGame(
          (x.items || []).find(
            (g: any) => String(g.assignmentId) === String(assignmentId),
          ) || null,
        ),
      )
      .catch((e) => setError(e.message))
      .finally(() => setGameLoading(false));
  }, [assignmentId]);

  useEffect(() => {
    if (!game || autoKeyChecked.current) return;
    autoKeyChecked.current = true;
    let target = "";
    try {
      target = window.sessionStorage.getItem(AUTO_START_KEY) || "";
      if (target) window.sessionStorage.removeItem(AUTO_START_KEY);
    } catch {
      return;
    }
    if (
      String(target) === String(game.assignmentId) &&
      game.status === "live" &&
      Number(game.attemptsRemaining ?? 0) > 0
    ) {
      setAutoStart(true);
    }
  }, [game]);

  const refreshGame = useCallback(async () => {
    if (!assignmentId) return;
    try {
      const x = await api<any>("/challenges/");
      const latest = (x.items || []).find(
        (g: any) => String(g.assignmentId) === String(assignmentId),
      );
      if (latest) setGame(latest);
    } catch {}
  }, [assignmentId]);

  if (!game)
    return (
      <div className="page">
        <Card>
          {gameLoading ? (
            <p role="status">
              <LoaderCircle className="games-spin" size={18} aria-hidden="true" />{" "}
              Loading game…
            </p>
          ) : (
            <p>{error || "Game not found."}</p>
          )}
          <Button icon={ArrowLeft} onClick={() => nav("/games")}>
            Back to games
          </Button>
        </Card>
      </div>
    );

  return (
    <GamePlayDialog title={game.title} onClose={() => nav("/games")}>
      <GameSession
        key={assignmentId}
        game={game}
        embedded
        autoStart={autoStart}
        onGameChange={(patch) =>
          setGame((current) => (current ? { ...current, ...patch } : current))
        }
        onRefresh={refreshGame}
        onExit={() => nav("/games")}
      />
    </GamePlayDialog>
  );
}

type Props = {
  game: Game;
  attempt: any;
  result: any;
  error: string;
  busy: boolean;
  start: () => void;
  submit: (x: any) => void;
  finish: (x?: any) => void;
  back: () => void;
  leaderboardRefresh: number;
  embedded?: boolean;
};
function Frame({
  game,
  attempt,
  result,
  error,
  busy,
  start,
  submit,
  finish,
  back,
  leaderboardRefresh,
  embedded = false,
  children,
}: {
  game: Game;
  attempt: any;
  result: any;
  error: string;
  busy: boolean;
  start: () => void;
  submit: (x: any) => void;
  finish: (x?: any) => void;
  back: () => void;
  leaderboardRefresh: number;
  embedded?: boolean;
  children: any;
}) {
  const startsIn = useCountdown(game.startAt);
  const roundsLeft = Math.max(0, Number(game.attemptsRemaining ?? 0));
  const isUpcoming = game.status === "upcoming";
  const deadlines = [game.due_at, game.endAt]
    .filter((value): value is string => Boolean(value))
    .sort(
      (a: string, b: string) =>
        new Date(a).getTime() - new Date(b).getTime(),
    );
  const deadline = deadlines[0] || null;
  const deadlineIsDue = Boolean(
    deadline &&
      game.due_at &&
      new Date(game.due_at).getTime() === new Date(deadline).getTime(),
  );
  const isExpired =
    game.status === "expired" ||
    Boolean(deadline && new Date(deadline).getTime() < Date.now());
  const isCompleted =
    game.status === "completed" ||
    (!isUpcoming && !isExpired && roundsLeft <= 0);
  const canPlay = !isUpcoming && !isExpired && roundsLeft > 0;
  const headline = isUpcoming
    ? "Coming up"
    : isExpired
      ? "Ended"
      : isCompleted
        ? "Completed"
        : "Ready to play";
  const meta = canPlay
    ? `${roundsLeft} ${roundsLeft === 1 ? "round" : "rounds"} left`
    : isUpcoming && startsIn
      ? `Starts in ${startsIn}`
      : "";
  const stateClass = isUpcoming
    ? "is-upcoming"
    : isExpired
      ? "is-expired"
      : isCompleted
        ? "is-completed"
        : "is-live";
  const hasPlayed = Number(game.attemptsUsed ?? 0) > 0;
  const metaRow = (
    <div className="game-play-meta" aria-label="Game details">
      {Number(game.xp_reward || 0) > 0 && (
        <Pill icon={Trophy}>Up to {Number(game.xp_reward)} XP</Pill>
      )}
      <Pill icon={Flag}>{gameTypeLabel(game.gameType || game.kind)}</Pill>
      {typeof game.attemptsRemaining === "number" && !isExpired && (
        <Pill icon={RotateCcw}>
          {roundsLeft} of {game.retries} round
          {game.retries === 1 ? "" : "s"} left
        </Pill>
      )}
      {isUpcoming && game.startAt && (
        <Pill icon={Clock3}>Starts {formatGameDate(game.startAt)}</Pill>
      )}
      {deadline && (
        <Pill icon={Clock3}>
          {isExpired ? "Ended on" : deadlineIsDue ? "Due" : "Ends"}{" "}
          {formatGameDate(deadline)}
        </Pill>
      )}
    </div>
  );
  return (
    <div className={embedded ? "game-play-embedded" : "page game-play-page"}>
      {!embedded && (
        <div className="game-play-top">
          <Link className="game-back-link" to="/games">
            <ArrowLeft size={17} />
            Games
          </Link>
        </div>
      )}
      {embedded ? (
        <div className="game-play-embedded-head">
          {game.description && <p>{game.description}</p>}
          {metaRow}
        </div>
      ) : (
        <header className="game-play-header">
          <h1>{game.title}</h1>
          {game.description && <p>{game.description}</p>}
          {metaRow}
        </header>
      )}
      {error && (
        <div className="game-play-error" role="alert">
          {error}
        </div>
      )}
      {result ? (
        <Card className="game-play-result">
          <div className="game-play-result-head">
            <span className="game-play-result-icon" aria-hidden="true">
              <CheckCircle2 size={24} />
            </span>
            <div className="game-play-result-main">
              <span className="eyebrow">
                {result.finalAttempt
                  ? result.earlyCompleted
                    ? "GAME FINISHED"
                    : "RESULT"
                  : "ATTEMPT SAVED"}
              </span>
              <h2>
                {result.finalAttempt
                  ? result.selectedScore != null
                    ? `${result.selectedScore} ${result.selectedScoreUnit || result.scoreUnit || ""}`.trim()
                    : "Finished"
                  : `${result.score} ${result.scoreUnit || ""}`.trim()}
              </h2>
              <p>
                {result.finalAttempt
                  ? Number(result.xp || 0) > 0
                    ? `+${Number(result.xp || 0)} XP`
                    : "No XP awarded"
                  : `${Number(result.attemptXp || 0)} XP this round`}
              </p>
            </div>
            <span className="pill">
              {Number(result.attemptsRemaining || 0) > 0
                ? `${result.attemptsRemaining} left`
                : "Done"}
            </span>
          </div>
          <GameAttemptBreakdown attempts={result.attempts} />
          <div className="game-play-actions">
            {Number(result.attemptsRemaining || 0) > 0 && (
              <>
                <Button icon={RotateCcw} onClick={start} disabled={busy}>
                  Play again
                </Button>
                <Button
                  variant="secondary"
                  icon={Flag}
                  onClick={() => finish()}
                  disabled={busy}
                >
                  Submit game
                </Button>
              </>
            )}
            <Button variant="secondary" icon={ArrowLeft} onClick={back}>
              {embedded ? "Close" : "Games"}
            </Button>
          </div>
        </Card>
      ) : attempt ? (
        <Card className="game-play-stage">{children}</Card>
      ) : (
        <Card className={`game-play-intro ${stateClass}`}>
          <span className="game-play-intro-icon" aria-hidden="true">
            {isCompleted ? (
              <CheckCircle2 size={24} />
            ) : isUpcoming || isExpired ? (
              <Clock3 size={24} />
            ) : (
              <Gamepad2 size={24} />
            )}
          </span>
          <div className="game-play-intro-main">
            <h2>{headline}</h2>
            {meta && <span>{meta}</span>}
          </div>
          {canPlay && (
            <div className="game-play-intro-actions">
              <Button icon={Play} onClick={start} disabled={busy}>
                {busy ? "Starting…" : hasPlayed ? "Play again" : "Play"}
              </Button>
              <Button
                variant="secondary"
                icon={Flag}
                onClick={() => finish()}
                disabled={busy}
              >
                Submit game
              </Button>
            </div>
          )}
        </Card>
      )}
      <GameLeaderboard gameId={game.id} refreshKey={leaderboardRefresh} />
    </div>
  );
}

function Reaction(p: Props) {
  const [phase, setPhase] = useState<"wait" | "go">("wait");
  const started = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!p.attempt) return;
    setPhase("wait");
    const delay = 900 + Math.floor(Math.random() * 1700);
    timer.current = window.setTimeout(() => {
      started.current = performance.now();
      setPhase("go");
    }, delay);
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [p.attempt?.attemptId]);
  return (
    <Frame {...p}>
      <button
        type="button"
        className={`reaction-game ${phase === "go" ? "is-go" : ""}`}
        onClick={() => {
          if (phase !== "go") return;
          p.submit({
            milliseconds: Math.round(performance.now() - started.current),
          });
          setPhase("wait");
        }}
        aria-label={phase === "go" ? "Tap now" : "Wait for the colour change"}
      >
        <span className="reaction-orbit">
          {phase === "go" ? "TAP!" : "WAIT"}
        </span>
        <strong>{phase === "go" ? "Tap now" : "Wait for green"}</strong>
      </button>
      <div className="game-play-actions game-play-finish">
        <Button
          variant="secondary"
          icon={Flag}
          disabled={p.busy}
          onClick={() => p.finish()}
        >
          Finish game
        </Button>
      </div>
    </Frame>
  );
}
function Sequence(p: Props) {
  const [phase, setPhase] = useState<"show" | "input">("show");
  const [index, setIndex] = useState(-1);
  const [answer, setAnswer] = useState<number[]>([]);
  const [pressed, setPressed] = useState<number | null>(null);
  const pressTimer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!p.attempt) return;
    setPhase("show");
    setIndex(-1);
    setAnswer([]);
    setPressed(null);
  }, [p.attempt?.attemptId]);
  useEffect(() => {
    if (!p.attempt || phase !== "show") return;
    const seq = p.attempt?.challenge?.sequence as number[] | undefined;
    if (!seq?.length) return;
    let step = 0;
    setIndex(seq.length ? seq[0] : -1);
    const id = window.setInterval(() => {
      step += 1;
      if (step >= seq.length) {
        window.clearInterval(id);
        window.setTimeout(() => setPhase("input"), 500);
        return;
      }
      setIndex(seq[step]);
    }, 700);
    return () => window.clearInterval(id);
  }, [p.attempt?.attemptId, phase]);
  useEffect(
    () => () => {
      if (pressTimer.current) window.clearTimeout(pressTimer.current);
    },
    [],
  );
  const seq = p.attempt?.challenge?.sequence || [];
  const cells = Array.from({ length: 16 }, (_, i) => i);
  return (
    <Frame {...p}>
      <div className="memory-game">
        <p className="memory-step">
          {phase === "show"
            ? "Watch"
            : `Repeat · ${Math.min(answer.length + 1, seq.length)}/${seq.length}`}
        </p>
        {phase === "show" ? (
          <div className="sequence-grid sequence-grid-4x4">
            {cells.map((n) => (
              <div
                key={n}
                className={`sequence-tile ${index === n ? "lit" : ""}`}
              ></div>
            ))}
          </div>
        ) : (
          <div className="sequence-grid sequence-grid-4x4">
            {cells.map((n) => (
              <button
                key={n}
                type="button"
                disabled={p.busy || answer.includes(n)}
                className={`sequence-tile ${pressed === n ? "pressed" : ""} ${answer.includes(n) ? "selected" : ""}`}
                aria-label={`Choose tile ${n + 1}`}
                onClick={() => {
                  if (answer.includes(n) || p.busy) return;
                  const next = [...answer, n];
                  setPressed(n);
                  if (pressTimer.current)
                    window.clearTimeout(pressTimer.current);
                  pressTimer.current = window.setTimeout(
                    () => setPressed(null),
                    220,
                  );
                  setAnswer(next);
                  if (next.length === seq.length)
                    p.submit({ sequence: next });
                }}
              ></button>
            ))}
          </div>
        )}
        <div className="game-play-actions game-play-finish">
          <Button
            variant="secondary"
            icon={Flag}
            disabled={p.busy}
            onClick={() => {
              if (phase === "input" && answer.length > 0)
                p.finish({ sequence: answer });
              else p.finish();
            }}
          >
            Finish game
          </Button>
        </div>
      </div>
    </Frame>
  );
}
function NumberMemory(p: Props) {
  const [visible, setVisible] = useState(true);
  const [answer, setAnswer] = useState("");
  const [digitIndex, setDigitIndex] = useState(0);
  const number = String(p.attempt?.challenge?.number ?? "");
  useEffect(() => {
    if (!p.attempt) return;
    setVisible(true);
    setAnswer("");
    setDigitIndex(0);
    let i = 0;
    const id = window.setInterval(() => {
      i += 1;
      if (i >= number.length) {
        window.clearInterval(id);
        window.setTimeout(() => setVisible(false), 550);
        return;
      }
      setDigitIndex(i);
    }, 520);
    return () => window.clearInterval(id);
  }, [p.attempt?.attemptId, number]);
  return (
    <Frame {...p}>
      {visible ? (
        <div className="number-memory-stage">
          <div className="number-memory-pop">{number[digitIndex] || "•"}</div>
          <div className="number-memory-progress">
            {number.split("").map((_, i) => (
              <i key={i} className={i <= digitIndex ? "seen" : ""} />
            ))}
          </div>
        </div>
      ) : (
        <form
          className="game-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (!p.attempt || !answer) return;
            p.submit({ number: answer });
          }}
        >
          <label>
            What was the number?
            <input
              autoFocus
              inputMode="numeric"
              value={answer}
              onChange={(e) => setAnswer(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          <Button type="submit" disabled={p.busy || !answer}>
            Submit
          </Button>
        </form>
      )}
      <div className="game-play-actions game-play-finish">
        <Button
          variant="secondary"
          icon={Flag}
          disabled={p.busy}
          onClick={() =>
            !visible && answer ? p.finish({ number: answer }) : p.finish()
          }
        >
          Finish game
        </Button>
      </div>
    </Frame>
  );
}
function VisualMemory(p: Props) {
  const size = Number(p.attempt?.challenge?.gridSize || 4);
  const targets = new Set<number>(p.attempt?.challenge?.targets || []);
  const [show, setShow] = useState(true);
  const [selected, setSelected] = useState<number[]>([]);
  useEffect(() => {
    if (!p.attempt) return;
    setShow(true);
    setSelected([]);
    const id = window.setTimeout(() => setShow(false), 2200);
    return () => window.clearTimeout(id);
  }, [p.attempt?.attemptId]);
  return (
    <Frame {...p}>
      {
        <div className="visual-memory-game">
          <p>{show ? "Watch" : "Tap what you remember"}</p>
          <div
            className="visual-grid"
            style={{ gridTemplateColumns: `repeat(${size},1fr)` }}
          >
            {Array.from({ length: size * size }, (_, i) => {
              const active = show ? targets.has(i) : selected.includes(i);
              return (
                <button
                  type="button"
                  key={i}
                  className={`visual-cell ${active ? "active" : ""}`}
                  disabled={show}
                  onClick={() =>
                    setSelected((v) =>
                      v.includes(i) ? v.filter((x) => x !== i) : [...v, i],
                    )
                  }
                ></button>
              );
            })}
          </div>
          {!show && (
            <Button
              icon={Send}
              disabled={p.busy}
              onClick={() => p.submit({ selected })}
            >
              Submit attempt
            </Button>
          )}
          <div className="game-play-actions game-play-finish">
            <Button
              variant="secondary"
              icon={Flag}
              disabled={p.busy}
              onClick={() => (!show ? p.finish({ selected }) : p.finish())}
            >
              Finish game
            </Button>
          </div>
        </div>
      }
    </Frame>
  );
}
function Typing(p: Props) {
  const [text, setText] = useState("");
  const [started, setStarted] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const left = useCountdown(p.game.endAt);
  useEffect(() => {
    setText("");
    setStarted(null);
    setNow(Date.now());
  }, [p.attempt?.attemptId]);
  useEffect(() => {
    if (!started) return;
    const id = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(id);
  }, [started]);
  const challenge = String(p.attempt?.challenge?.text || "");
  const elapsed = started ? Math.max(0, now - started) : 0;
  const chars = Math.min(text.length, challenge.length);
  const correct = Array.from(
    { length: chars },
    (_, i) => text[i] === challenge[i],
  ).filter(Boolean).length;
  const accuracy = chars ? Math.round((correct / chars) * 100) : 100;
  const wpm =
    started && elapsed > 0 ? Math.round(correct / 5 / (elapsed / 60000)) : 0;
  return (
    <Frame {...p}>
      {
        <form
          className="game-form typing-master"
          onSubmit={(e) => {
            e.preventDefault();
            if (started) p.submit({ text, durationMs: Date.now() - started });
          }}
        >
          <div className="typing-metrics">
            <div>
              <strong>{started ? wpm : "–"}</strong>
              <span>WPM</span>
            </div>
            <div>
              <strong>{started ? `${accuracy}%` : "–"}</strong>
              <span>Accuracy</span>
            </div>
            <div>
              <strong>
                {Math.round((chars / Math.max(1, challenge.length)) * 100)}%
              </strong>
              <span>Progress</span>
            </div>
            {left && (
              <div>
                <strong>{left}</strong>
                <span>Time left</span>
              </div>
            )}
          </div>
          <div className="typing-window">
            <div className="typing-passage" aria-label="Typing passage">
              {Array.from(challenge).map((char, i) => {
                const typed = text[i];
                const state =
                  typed == null
                    ? i === text.length
                      ? "current"
                      : "pending"
                    : typed === char
                      ? "correct"
                      : "incorrect";
                return (
                  <span key={i} className={`typing-char ${state}`}>
                    {char === " " ? " " : char}
                  </span>
                );
              })}
            </div>
          </div>
          <label className="typing-input-label">
            Type here
            <textarea
              autoFocus
              value={text}
              onPaste={(e) => e.preventDefault()}
              onChange={(e) => {
                const next = e.target.value.slice(0, challenge.length);
                if (!started && next.length > 0) {
                  const timestamp = Date.now();
                  setStarted(timestamp);
                  setNow(timestamp);
                }
                setText(next);
              }}
              spellCheck={false}
            />
          </label>
          <div className="game-play-actions game-play-finish">
            <Button
              icon={Send}
              type="submit"
              disabled={p.busy || text.length === 0 || !started}
            >
              Submit attempt
            </Button>
            <Button
              variant="secondary"
              icon={Flag}
              type="button"
              disabled={p.busy}
              onClick={() =>
                started && text.length > 0
                  ? p.finish({ text, durationMs: Date.now() - started })
                  : p.finish()
              }
            >
              Finish game
            </Button>
          </div>
        </form>
      }
    </Frame>
  );
}
