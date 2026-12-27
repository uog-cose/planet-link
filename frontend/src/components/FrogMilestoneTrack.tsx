import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { CheckCircle2, Crosshair, Flag, LockKeyhole, Trophy } from "lucide-react";
import { avatarAsset } from "./QuestArt";
import { layoutTrackStops, useElementSize } from "./trackLayout";
import "./FrogMilestoneTrack.css";

export type FrogMilestone = {
  tier?: string | null;
  xp?: number | string | null;
  color?: string | null;
  rewardName?: string | null;
  mysteryBox?: boolean;
};

export type FrogRung = {
  id?: number | string | null;
  name?: string | null;
  xp?: number | string | null;
  bonusXp?: number | string | null;
  rewardName?: string | null;
  active?: boolean | null;
  unlocked?: boolean | null;
  unlockedAt?: string | null;
};

type Props = {
  currentXp: number;
  awards: readonly FrogMilestone[];
  rungs: readonly FrogRung[];
  avatar?: string | null;
  avatarImageUrl?: string | null;
  playerName?: string | null;
  milestoneCount?: number;
  milestoneColor?: string | null;
};
type BaseStop = {
  kind: "milestone" | "rung";
  threshold: number;
  label: string;
  sublabel: string;
  color: string;
  key: string;
  unlockedHint: boolean;
  side?: "left" | "right";
};
type Stop = BaseStop & { bottom: number };

const TOP = 76;
const BOTTOM = 76;

function nonNegative(value: unknown): number {
  const n = Number(value);
  return Number.isFinite(n) ? Math.max(0, n) : 0;
}

function normalizeMilestoneColor(value: unknown): string {
  if (typeof value !== "string") return "var(--kid-purple, #7046df)";
  const color = value.trim();
  return /^#[\da-f]{3,8}$/i.test(color) || /^(rgb|rgba|hsl|hsla)\([\d\s.,%+-]+\)$/i.test(color) || /^[a-z]{3,24}$/i.test(color)
    ? color
    : "var(--kid-purple, #7046df)";
}

export function FrogMilestoneTrack({
  currentXp,
  awards,
  rungs = [],
  avatar,
  avatarImageUrl,
  playerName,
  milestoneCount,
  milestoneColor: milestoneColorProp,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const frogRef = useRef<HTMLDivElement>(null);
  const [viewportRef, viewportSize] = useElementSize<HTMLDivElement>();
  const previousXpRef = useRef(nonNegative(currentXp));
  const [isJumping, setIsJumping] = useState(false);
  const [avatarFailed, setAvatarFailed] = useState(false);
  const xp = nonNegative(currentXp);
  const avatarSrc = !avatarFailed
    ? avatarImageUrl || avatarAsset(avatar)
    : avatarAsset(avatar);
  const displayName = String(playerName || "").trim();

  const baseStops = useMemo<BaseStop[]>(() => {
    const milestones = (Array.isArray(awards) ? awards : [])
      .map((award, index) => {
        const threshold = nonNegative(award?.xp);
        return {
          kind: "milestone" as const,
          threshold,
          label: String(award?.tier || `Milestone ${index + 1}`).trim(),
          sublabel: String(award?.rewardName || "").trim(),
          color: normalizeMilestoneColor(award?.color),
          key: `milestone-${String(award?.tier || "milestone")}-${threshold}-${index}`,
          unlockedHint: false,
        };
      })
      .filter((stop) => stop.threshold > 0);
    const rungStops = (Array.isArray(rungs) ? rungs : [])
      .filter((rung) => rung && rung.active !== false)
      .map((rung, index) => {
        const threshold = nonNegative(rung?.xp);
        const bonus = nonNegative(rung?.bonusXp);
        const rewardName = String(rung?.rewardName || "").trim();
        const details = [
          rewardName,
          bonus > 0 ? `+${bonus.toLocaleString()} bonus XP` : "",
        ].filter(Boolean);
        return {
          kind: "rung" as const,
          threshold,
          label: String(rung?.name || `Rung ${index + 1}`).trim(),
          sublabel: details.join(" · "),
          color: "#e59a1a",
          key: `rung-${String(rung?.id ?? index)}-${threshold}`,
          unlockedHint: Boolean(rung?.unlocked),
        };
      })
      .filter((stop) => stop.threshold > 0)
      .sort((a, b) => a.threshold - b.threshold)
      .map((rung, index) => ({
        ...rung,
        side: (index % 2 === 0 ? "left" : "right") as "left" | "right",
      }));
    return [...milestones, ...rungStops].sort((a, b) =>
      a.threshold !== b.threshold
        ? a.threshold - b.threshold
        : a.kind === b.kind
          ? 0
          : a.kind === "milestone"
            ? -1
            : 1,
    );
  }, [awards, rungs]);

  const { stops, trackHeight } = useMemo(
    () =>
      layoutTrackStops(baseStops, {
        viewportHeight: viewportSize.height,
        viewportWidth: viewportSize.width,
        top: TOP,
        bottom: BOTTOM,
        fallbackViewportHeight: 410,
      }),
    [baseStops, viewportSize.height, viewportSize.width],
  );

  const maxXp = stops[stops.length - 1]?.threshold || Math.max(xp, 1);
  const frogBottom = useMemo(() => {
    if (!stops.length) return BOTTOM;
    for (let index = 0; index < stops.length; index += 1) {
      const next = stops[index];
      if (xp < next.threshold) {
        const previous = index > 0 ? stops[index - 1] : null;
        const previousXp = previous?.threshold ?? 0;
        const previousBottom = previous?.bottom ?? BOTTOM;
        const span = next.threshold - previousXp;
        const fraction = span > 0 ? (xp - previousXp) / span : 0;
        return (
          previousBottom +
          Math.max(0, Math.min(1, fraction)) * (next.bottom - previousBottom)
        );
      }
    }
    return stops[stops.length - 1].bottom;
  }, [stops, xp]);
  const nextStop = stops.find((stop) => xp < stop.threshold);
  const unlocked = stops.filter((stop) => xp >= stop.threshold).length;
  const percent = stops.length ? Math.min(100, Math.round((xp / maxXp) * 100)) : 0;
  const completedMilestones = stops.filter(
    (stop) => stop.kind === "milestone" && xp >= stop.threshold,
  );
  const computedMilestoneCount = completedMilestones.length;
  const completedCount =
    typeof milestoneCount === "number" && Number.isFinite(milestoneCount)
      ? Math.max(0, Math.round(milestoneCount))
      : computedMilestoneCount;
  const avatarMilestoneColor = milestoneColorProp
    ? normalizeMilestoneColor(milestoneColorProp)
    : completedMilestones[computedMilestoneCount - 1]?.color || "#6f778d";

  const centerOnFrog = useCallback((behavior: ScrollBehavior = "smooth") => {
    const viewport = scrollRef.current;
    const frog = frogRef.current;
    if (!viewport || !frog) return;
    const target = frog.offsetTop - viewport.clientHeight * 0.62;
    viewport.scrollTo({
      top: Math.max(0, Math.min(target, viewport.scrollHeight - viewport.clientHeight)),
      behavior,
    });
  }, []);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => centerOnFrog("auto"));
    return () => window.cancelAnimationFrame(frame);
  }, [centerOnFrog, xp, trackHeight, frogBottom]);

  useEffect(() => {
    if (previousXpRef.current === xp) return;
    previousXpRef.current = xp;
    setIsJumping(true);
    const timeout = window.setTimeout(() => setIsJumping(false), 650);
    return () => window.clearTimeout(timeout);
  }, [xp]);

  return (
    <article
      className="yq-kid-score-card yq-kid-score-you yq-frog-card"
      style={
        { "--player-milestone-color": avatarMilestoneColor } as CSSProperties
      }
    >
      <div className="yq-kid-score-top">
        <span className="yq-frog-heading-icon" aria-hidden="true">
          <img
            src={avatarSrc}
            alt=""
            loading="eager"
            onError={() => setAvatarFailed(true)}
          />
        </span>
        <span className="yq-kid-chip">Your progress</span>
      </div>
      <div className="yq-frog-score-row">
        <div>
          <strong className="yq-kid-big-number">{xp.toLocaleString()} <small>XP</small></strong>
          {/* <p className="yq-frog-subtitle">Every little win moves you forward!</p> */}
        </div>
        {/* <div className="yq-frog-progress-stat" aria-label={`${percent}% of milestone track completed`}>
          <strong>{percent}%</strong><span>progress</span>
        </div> */}
      </div>
      {stops.length ? (
        <div className="yq-frog-viewport" ref={viewportRef}>
          <button type="button" className="yq-frog-recenter" onClick={() => centerOnFrog()} aria-label="Center the view on your progress">
            <Crosshair size={15} /><span>Find me</span>
          </button>
          <div className="yq-frog-scroll" ref={scrollRef} tabIndex={0} aria-label="Scrollable milestone track">
            <div className="yq-frog-track" style={{ height: `${trackHeight}px` }}>
              <div className="yq-frog-lane" aria-hidden="true" />
              <div className="yq-frog-start" style={{ bottom: `${BOTTOM - 8}px` }}><span>🚦</span><b>START</b><small>0 XP</small></div>
              {stops.map((stop, index) => {
                const isUnlocked = xp >= stop.threshold || (stop.kind === "rung" && stop.unlockedHint);
                return (
                  <div
                    key={stop.key}
                    className={`yq-frog-gate${stop.kind === "rung" ? ` is-rung is-rung-${stop.side || "left"}` : ""}${isUnlocked ? " is-unlocked" : ""}`}
                    style={{ bottom: `${stop.bottom}px`, "--milestone-color": stop.color } as CSSProperties}
                    title={stop.sublabel ? `${stop.label} — ${stop.sublabel}` : stop.label}
                    aria-label={`${stop.kind === "rung" ? "Rung: " : ""}${stop.label}, ${stop.threshold.toLocaleString()} XP, ${isUnlocked ? "unlocked" : "locked"}`}
                  >
                    <span className="yq-frog-gate-icon" aria-hidden="true">{isUnlocked ? <CheckCircle2 size={17} /> : <LockKeyhole size={16} />}</span>
                    <span className="yq-frog-gate-copy"><strong>{stop.label}</strong>{stop.sublabel ? <small>{stop.sublabel}</small> : null}</span>
                    <span className="yq-frog-gate-xp">{stop.threshold.toLocaleString()} XP</span>
                    {stop.kind === "rung" ? (
                      <span className="yq-frog-rung-badge" aria-hidden="true"><Flag size={12} /></span>
                    ) : (
                      <span className="yq-frog-gate-number" aria-hidden="true">{index + 1}</span>
                    )}
                  </div>
                );
              })}
              <div
                ref={frogRef}
                className={`yq-frog-avatar${isJumping ? " is-jumping" : ""}`}
                style={{
                  bottom: `${frogBottom}px`,
                  "--milestone-border": avatarMilestoneColor,
                } as CSSProperties}
                role="img"
                aria-label={`${displayName || "Your"} progress: ${xp.toLocaleString()} XP, ${completedCount} milestone${completedCount === 1 ? "" : "s"} completed`}
              >
                <span className="yq-progress-marker-photo" aria-hidden="true">
                  <img
                    src={avatarSrc}
                    alt=""
                    loading="eager"
                    onError={() => setAvatarFailed(true)}
                  />
                </span>
                <span className="yq-frog-avatar-count" aria-hidden="true">
                  {completedCount}
                </span>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="yq-frog-empty"><span className="yq-progress-empty-avatar" aria-hidden="true"><img src={avatarSrc} alt="" onError={() => setAvatarFailed(true)} /></span><div><strong>Your adventure is ready!</strong><p>Your youth worker or administrator hasn't configured any XP milestones yet.</p></div></div>
      )}
      <div className="yq-frog-footer" aria-live="polite">
        {nextStop ? <><Trophy size={16} aria-hidden="true" /><span><strong>{(nextStop.threshold - xp).toLocaleString()} XP to go</strong> until {nextStop.label}</span></>
          : stops.length ? <><CheckCircle2 size={16} aria-hidden="true" /><span><strong>All checkpoints unlocked!</strong> You're a superstar!</span></>
          : <span>Keep earning XP and your milestones will appear here.</span>}
      </div>
    </article>
  );
}

export default FrogMilestoneTrack;
