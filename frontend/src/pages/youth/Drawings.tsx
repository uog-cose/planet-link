import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { useLiveDashboard } from "../../hooks/useLiveDashboard";
import { flushOfflineQueue, queueWrite } from "../../offlineQueue";
import { Button, Card } from "../../components/ui";
import { EmptyCard } from "../../components/EmptyCard";
import { GameAttemptBreakdown } from "../../components/GameAttemptBreakdown";
import { GameLeaderboard } from "../../components/GameLeaderboard";
import {
  ArrowLeft,
  CheckCircle2,
  Clock3,
  Flag,
  Gamepad2,
  Play,
  RotateCcw,
  Send,
  Target,
  Dot,
} from "lucide-react";
import { celebrateAward } from "../../components/AwardCelebration";
import { generateUUID } from "../../utils/uuid";
type Game = {
  id: number;
  assignmentId: number;
  title: string;
  description: string;
  shape: string;
  scoreRanges: any[];
  startAt: string | null;
  endAt: string | null;
  due_at?: string | null;
  retries: number;
  attemptsUsed: number;
  attemptsRemaining: number | null;
  status: string;
};
type Point = [number, number];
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
export function Drawings({ liveTick = 0 }: { liveTick?: number }) {
  const nav = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedAssignmentId = searchParams.get("assignmentId");
  const [game, setGame] = useState<Game | null>(null);
  const [stage, setStage] = useState<"intro" | "play" | "result">("intro");
  const [result, setResult] = useState<any>(null);
  const [leaderboardRefresh, setLeaderboardRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const startsIn = useCountdown(game?.startAt ?? null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameRef = useRef<HTMLDivElement | null>(null);
  const strokes = useRef<Point[][]>([]);
  const active = useRef<Point[] | null>(null);
  const load = () =>
    api<any>("/challenges/")
      .then((x) => {
        const items = Array.isArray(x.items) ? x.items : [];
        const selected = requestedAssignmentId
          ? items.find(
              (g: any) =>
                String(g.assignmentId) === String(requestedAssignmentId) &&
                g.kind === "drawing",
            )
          : items.find((g: any) => g.kind === "drawing" && g.status === "live");
        setGame(selected || null);
      })
      .catch(() => setGame(null));
  useEffect(() => {
    load();
  }, [liveTick, requestedAssignmentId]);
  useLiveDashboard("dashboard", () => { void load(); });
  const guideDots = (shape: string) => {
    const common = [
      ["18%", "22%"],
      ["34%", "12%"],
      ["50%", "9%"],
      ["66%", "12%"],
      ["82%", "22%"],
      ["89%", "50%"],
      ["82%", "78%"],
      ["66%", "88%"],
      ["50%", "91%"],
      ["34%", "88%"],
      ["18%", "78%"],
      ["11%", "50%"],
    ];
    if (shape.toLowerCase().includes("triangle"))
      return [
        ["50%", "8%"],
        ["24%", "82%"],
        ["76%", "82%"],
        ["50%", "8%"],
      ];
    if (
      shape.toLowerCase().includes("square") ||
      shape.toLowerCase().includes("rectangle")
    )
      return [
        ["24%", "20%"],
        ["50%", "20%"],
        ["76%", "20%"],
        ["76%", "50%"],
        ["76%", "80%"],
        ["50%", "80%"],
        ["24%", "80%"],
        ["24%", "50%"],
      ];
    if (shape.toLowerCase().includes("pentagon"))
      return [
        ["50%", "8%"],
        ["82%", "34%"],
        ["68%", "82%"],
        ["32%", "82%"],
        ["18%", "34%"],
        ["50%", "8%"],
      ];
    if (shape.toLowerCase().includes("hexagon"))
      return [
        ["30%", "12%"],
        ["70%", "12%"],
        ["88%", "50%"],
        ["70%", "88%"],
        ["30%", "88%"],
        ["12%", "50%"],
        ["30%", "12%"],
      ];
    return common;
  };
  useEffect(() => {
    if (stage !== "play") return;
    const c = canvasRef.current;
    if (!c) return;
    const frame = frameRef.current;
    if (!frame) return;
    const ctx = c.getContext("2d")!;
    const resize = () => {
      const rect = frame.getBoundingClientRect();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      c.width = Math.max(320, Math.floor(rect.width * dpr));
      c.height = Math.max(260, Math.floor(rect.height * dpr));
      c.style.width = "100%";
      c.style.height = "100%";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.lineWidth = 4;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = "var(--accent)";
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(frame);
    const pos = (e: PointerEvent): Point => {
      const r = c.getBoundingClientRect();
      return [
        ((e.clientX - r.left) / r.width) * 1000,
        ((e.clientY - r.top) / r.height) * 800,
      ];
    };
    const drawPos = (p: Point): Point => {
      const r = c.getBoundingClientRect();
      return [(p[0] / 1000) * r.width, (p[1] / 800) * r.height];
    };
    const start = (e: PointerEvent) => {
      c.setPointerCapture(e.pointerId);
      const p = pos(e);
      active.current = [p];
      const dp = drawPos(p);
      ctx.beginPath();
      ctx.moveTo(dp[0], dp[1]);
    };
    const move = (e: PointerEvent) => {
      if (!active.current) return;
      const p = pos(e);
      active.current.push(p);
      const dp = drawPos(p);
      ctx.lineTo(dp[0], dp[1]);
      ctx.stroke();
      requestPreview([...strokes.current, active.current!]);
    };
    const end = () => {
      if (active.current && active.current.length > 1) {
        strokes.current.push(active.current);
        requestPreview();
      }
      active.current = null;
    };
    c.addEventListener("pointerdown", start);
    c.addEventListener("pointermove", move);
    c.addEventListener("pointerup", end);
    c.addEventListener("pointercancel", end);
    return () => {
      ro.disconnect();
      c.removeEventListener("pointerdown", start);
      c.removeEventListener("pointermove", move);
      c.removeEventListener("pointerup", end);
      c.removeEventListener("pointercancel", end);
    };
  }, [stage]);
  const previewTimer = useRef<number | undefined>(undefined);
  const requestPreview = (previewStrokes: Point[][] = strokes.current) => {
    if (!game || previewStrokes.flat().length < 8) return;
    if (previewTimer.current) window.clearTimeout(previewTimer.current);
    previewTimer.current = window.setTimeout(async () => {
      try {
        const r = await api<any>("/drawings/submit/", {
          method: "POST",
          body: JSON.stringify({
            gameId: game.id,
            assignmentId: requestedAssignmentId
              ? Number(requestedAssignmentId)
              : game.assignmentId,
            strokes: previewStrokes,
            preview: true,
          }),
        });
        setPreview(r);
      } catch {}
    }, 450);
  };
  const clear = () => {
    const c = canvasRef.current;
    c?.getContext("2d")?.clearRect(0, 0, c.width, c.height);
    strokes.current = [];
    setPreview(null);
  };
  const send = async () => {
    if (!game) return;
    const request = {
      gameId: game.id,
      assignmentId: requestedAssignmentId
        ? Number(requestedAssignmentId)
        : game.assignmentId,
      strokes: strokes.current,
      preview: false,
    };
    const idempotencyKey = generateUUID();
    setBusy(true);
    setError("");
    try {
      const r = await api<any>(
        "/drawings/submit/",
        { method: "POST", body: JSON.stringify(request) },
        false,
        idempotencyKey,
      );
      setResult(r);
      setStage("result");
      setLeaderboardRefresh((n) => n + 1);
      const attemptXp = Number(r.attemptXp || 0);
      const bestXp = Number(r.bestXp ?? attemptXp);
      celebrateAward({
        title: r.finalAttempt
          ? `+${r.awardedXp || r.xp || 0} XP awarded`
          : "Drawing recorded",
        body: r.finalAttempt
          ? "Your selected drawing result has been saved."
          : `You scored ${attemptXp} XP this attempt. Best so far: ${bestXp} XP.`,
        kind: "game-score",
        pending: !r.finalAttempt,
        performance: Number(r.selectedScore ?? r.accuracy ?? 0),
        xp: r.finalAttempt ? Number(r.awardedXp || r.xp || 0) : attemptXp,
      });
      load();
    } catch (e) {
      if (
        !navigator.onLine ||
        !(e as any)?.status ||
        Number((e as any).status) >= 500
      ) {
        await queueWrite("/drawings/submit/", request, idempotencyKey);
        setResult({ queued: true });
        setStage("result");
      } else setResult({ error: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const finish = async () => {
    if (!game) return;
    const assignmentId = requestedAssignmentId
      ? Number(requestedAssignmentId)
      : game.assignmentId;
    const hasStrokes = strokes.current.flat().length >= 8;
    const submitRequest = {
      gameId: game.id,
      assignmentId,
      strokes: strokes.current,
      preview: false,
      finish: true,
    };
    const finishRequest = { gameId: game.id, assignmentId };
    const submitKey = generateUUID();
    setBusy(true);
    setError("");
    try {
      let r: any;
      if (hasStrokes) {
        try {
          r = await api<any>(
            "/drawings/submit/",
            { method: "POST", body: JSON.stringify(submitRequest) },
            false,
            submitKey,
          );
        } catch (err) {
          if (Number((err as any)?.status) === 400) {
            r = await api<any>("/drawings/finish/", {
              method: "POST",
              body: JSON.stringify(finishRequest),
            });
          } else {
            throw err;
          }
        }
      } else {
        r = await api<any>("/drawings/finish/", {
          method: "POST",
          body: JSON.stringify(finishRequest),
        });
      }
      setResult(r);
      setStage("result");
      setLeaderboardRefresh((n) => n + 1);
      const awardedXp = Number(r.awardedXp ?? r.xp ?? 0);
      celebrateAward({
        title: awardedXp > 0 ? `+${awardedXp} XP awarded` : "Game finished",
        body:
          awardedXp > 0
            ? "Great work — your best drawing has been recorded."
            : "Your game has been finished.",
        kind: "game-score",
        pending: false,
        performance: Number(r.selectedScore ?? r.accuracy ?? 0),
        xp: awardedXp,
      });
      load();
    } catch (e) {
      if (
        !navigator.onLine ||
        !(e as any)?.status ||
        Number((e as any).status) >= 500
      ) {
        if (hasStrokes) {
          await queueWrite("/drawings/submit/", submitRequest, submitKey);
        } else {
          await queueWrite("/drawings/finish/", finishRequest, generateUUID());
        }
        setResult({ queued: true });
        setStage("result");
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    const on = () => {
      void flushOfflineQueue();
    };
    window.addEventListener("online", on);
    return () => window.removeEventListener("online", on);
  }, []);
  if (!game)
    return (
      <div className="page game-play-page">
        <div className="game-play-top">
          <Link className="game-back-link" to="/games">
            <ArrowLeft size={17} />
            Games
          </Link>
        </div>
        <EmptyCard
          icon={Target}
          title="No game is ready yet"
          body="Your next drawing activity will appear here when it is available."
        />
      </div>
    );
  const roundsLeft = Math.max(0, Number(game.attemptsRemaining ?? 0));
  const isUpcoming = game.status === "upcoming";
  const deadlines = [game.due_at, game.endAt]
    .filter((value): value is string => Boolean(value))
    .sort(
      (a: string, b: string) =>
        new Date(a).getTime() - new Date(b).getTime(),
    );
  const deadline = deadlines[0] || null;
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
  const resetForRetry = () => {
    clear();
    setError("");
    setResult(null);
    setStage("play");
    load();
  };
  const resultScore = result
    ? Number(
        result.finalAttempt
          ? result.selectedScore ?? result.accuracy ?? result.score
          : result.accuracy ?? result.score,
      )
    : 0;
  return (
    <div className="page game-play-page">
      <div className="game-play-top">
        <Link className="game-back-link" to="/games">
          <ArrowLeft size={17} />
          Games
        </Link>
      </div>
      <header className="game-play-header">
        <h1>{game.title}</h1>
        {game.description && <p>{game.description}</p>}
      </header>
      {error && (
        <div className="game-play-error" role="alert">
          {error}
        </div>
      )}
      {stage === "result" && result ? (
        <Card className="game-play-result">
          {result.queued ? (
            <>
              <div className="game-play-result-head">
                <span className="game-play-result-icon" aria-hidden="true">
                  <CheckCircle2 size={24} />
                </span>
                <div className="game-play-result-main">
                  <span className="eyebrow">SAVED OFFLINE</span>
                  <h2>Saved</h2>
                </div>
                <span className="pill">Queued</span>
              </div>
              <div className="game-play-actions">
                <Button icon={RotateCcw} onClick={resetForRetry}>
                  Keep playing
                </Button>
                <Button
                  variant="secondary"
                  icon={ArrowLeft}
                  onClick={() => nav("/games")}
                >
                  Games
                </Button>
              </div>
            </>
          ) : result.error ? (
            <>
              <div className="game-play-result-head">
                <span className="game-play-result-icon" aria-hidden="true">
                  <Target size={24} />
                </span>
                <div className="game-play-result-main">
                  <span className="eyebrow">NOT SAVED</span>
                  <h2>Try again</h2>
                </div>
              </div>
              <div className="game-play-actions">
                <Button
                  variant="secondary"
                  icon={ArrowLeft}
                  onClick={() => nav("/games")}
                >
                  Games
                </Button>
              </div>
            </>
          ) : (
            <>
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
                    {result.finalAttempt && result.selectedScore == null
                      ? "Finished"
                      : resultScore}
                  </h2>
                </div>
                <span className="pill">
                  {Number(result.attemptsRemaining || 0) > 0
                    ? `${result.attemptsRemaining} left`
                    : "Done"}
                </span>
              </div>
              <div className="game-play-actions">
                {Number(result.attemptsRemaining || 0) > 0 && (
                  <>
                    <Button icon={RotateCcw} onClick={resetForRetry}>
                      Play again
                    </Button>
                    <Button
                      variant="secondary"
                      icon={Flag}
                      onClick={finish}
                      disabled={busy}
                    >
                      Finish game
                    </Button>
                  </>
                )}
                <Button
                  variant="secondary"
                  icon={ArrowLeft}
                  onClick={() => nav("/games")}
                >
                  Games
                </Button>
              </div>
            </>
          )}
        </Card>
      ) : stage === "play" ? (
        <Card className="game-play-stage drawing-game">
          <div className="game-play-stage-head">
            <span className="eyebrow">{game.shape}</span>
            {preview && !preview.error && (
              <strong>{preview.accuracy}% match</strong>
            )}
          </div>
          <div className="canvas-target drawing-stage" ref={frameRef}>
            <canvas ref={canvasRef} />
            <div className={`target-outline shape-${game.shape}`}></div>
            <div className="reference-dots" aria-hidden="true">
              {guideDots(game.shape).map(([x, y], i) => (
                <span key={i} style={{ left: x, top: y }}>
                  <Dot size={13} />
                </span>
              ))}
            </div>
          </div>
          <div className="drawing-live-meter" aria-live="polite">
            {preview?.error
              ? ""
              : preview
                ? `Accuracy ${preview.accuracy}`
                : "Trace the guide"}
          </div>
          <div className="game-play-actions drawing-game-actions">
            <Button
              variant="secondary"
              icon={RotateCcw}
              onClick={clear}
              disabled={busy}
            >
              Clear
            </Button>
            <Button variant="secondary" icon={Send} disabled={busy} onClick={send}>
              {busy ? "Scoring…" : "Submit attempt"}
            </Button>
            <Button icon={Flag} disabled={busy} onClick={finish}>
              Finish game
            </Button>
          </div>
        </Card>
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
            <Button icon={Play} onClick={() => setStage("play")}>
              Play
            </Button>
          )}
        </Card>
      )}
      <GameLeaderboard gameId={game.id} refreshKey={leaderboardRefresh} />
    </div>
  );
}
