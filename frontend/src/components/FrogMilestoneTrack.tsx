import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { CheckCircle2, Crosshair, LockKeyhole, Trophy } from "lucide-react";
import { avatarAsset } from "./QuestArt";
import "./FrogMilestoneTrack.css";

export type FrogMilestone = {
  tier?: string | null;
  xp?: number | string | null;
  color?: string | null;
  rewardName?: string | null;
  mysteryBox?: boolean;
};

type Props = {
  currentXp: number;
  awards: readonly FrogMilestone[];
  avatar?: string | null;
  avatarImageUrl?: string | null;
  playerName?: string | null;
};
type Stop = FrogMilestone & { threshold: number; label: string; color: string; key: string; bottom: number };

const MIN_HEIGHT = 520;
const TOP = 76;
const BOTTOM = 76;
const PER_STOP = 92;

function nonNegative(value: unknown): number {
  const n = Number(value);
  return Number.isFinite(n) ? Math.max(0, n) : 0;
}

function milestoneColor(value: unknown): string {
  if (typeof value !== "string") return "var(--kid-purple, #7046df)";
  const color = value.trim();
  return /^#[\da-f]{3,8}$/i.test(color) || /^(rgb|rgba|hsl|hsla)\([\d\s.,%+-]+\)$/i.test(color) || /^[a-z]{3,24}$/i.test(color)
    ? color
    : "var(--kid-purple, #7046df)";
}

export function FrogMilestoneTrack({
  currentXp,
  awards,
  avatar,
  avatarImageUrl,
  playerName,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const frogRef = useRef<HTMLDivElement>(null);
  const previousXpRef = useRef(nonNegative(currentXp));
  const [isJumping, setIsJumping] = useState(false);
  const [avatarFailed, setAvatarFailed] = useState(false);
  const xp = nonNegative(currentXp);
  const avatarSrc = !avatarFailed
    ? avatarImageUrl || avatarAsset(avatar)
    : avatarAsset(avatar);
  const displayName = String(playerName || "").trim();

  const stops = useMemo<Stop[]>(() => {
    const valid = (Array.isArray(awards) ? awards : [])
      .map((award, index) => {
        const threshold = nonNegative(award?.xp);
        return {
          ...award,
          threshold,
          label: String(award?.tier || `Milestone ${index + 1}`).trim(),
          color: milestoneColor(award?.color),
          key: `${String(award?.tier || "milestone")}-${threshold}-${index}`,
          bottom: 0,
        };
      })
      .filter((award) => award.threshold > 0)
      .sort((a, b) => a.threshold - b.threshold);
    const max = valid[valid.length - 1]?.threshold || 1;
    const usable = Math.max(MIN_HEIGHT - TOP - BOTTOM, valid.length * PER_STOP);
    return valid.map((stop) => ({ ...stop, bottom: BOTTOM + (stop.threshold / max) * usable }));
  }, [awards]);

  const maxXp = stops[stops.length - 1]?.threshold || Math.max(xp, 1);
  const usableHeight = Math.max(MIN_HEIGHT - TOP - BOTTOM, stops.length * PER_STOP);
  const trackHeight = TOP + usableHeight + BOTTOM;
  const frogBottom = BOTTOM + Math.min(1, xp / maxXp) * usableHeight;
  const nextStop = stops.find((stop) => xp < stop.threshold);
  const unlocked = stops.filter((stop) => xp >= stop.threshold).length;
  const percent = stops.length ? Math.min(100, Math.round((xp / maxXp) * 100)) : 0;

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
  }, [centerOnFrog, xp, trackHeight]);

  useEffect(() => {
    if (previousXpRef.current === xp) return;
    previousXpRef.current = xp;
    setIsJumping(true);
    const timeout = window.setTimeout(() => setIsJumping(false), 650);
    return () => window.clearTimeout(timeout);
  }, [xp]);

  return (
    <article className="yq-kid-score-card yq-kid-score-you yq-frog-card">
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
        <div className="yq-frog-viewport">
          <button type="button" className="yq-frog-recenter" onClick={() => centerOnFrog()} aria-label="Center the view on your progress">
            <Crosshair size={15} /><span>Find me</span>
          </button>
          <div className="yq-frog-scroll" ref={scrollRef} tabIndex={0} aria-label="Scrollable milestone track">
            <div className="yq-frog-track" style={{ height: `${trackHeight}px` }}>
              <div className="yq-frog-lane" aria-hidden="true" />
              <div className="yq-frog-start" style={{ bottom: `${BOTTOM - 8}px` }}><span>🚦</span><b>START</b><small>0 XP</small></div>
              {stops.map((stop, index) => {
                const isUnlocked = xp >= stop.threshold;
                return (
                  <div key={stop.key} className={`yq-frog-gate${isUnlocked ? " is-unlocked" : ""}`} style={{ bottom: `${stop.bottom}px`, "--milestone-color": stop.color } as CSSProperties} aria-label={`${stop.label}, ${stop.threshold.toLocaleString()} XP, ${isUnlocked ? "unlocked" : "locked"}`}>
                    <span className="yq-frog-gate-icon" aria-hidden="true">{isUnlocked ? <CheckCircle2 size={17} /> : <LockKeyhole size={16} />}</span>
                    <span className="yq-frog-gate-copy"><strong>{stop.label}</strong>{stop.rewardName ? <small>{stop.rewardName}</small> : null}</span>
                    <span className="yq-frog-gate-xp">{stop.threshold.toLocaleString()} XP</span>
                    <span className="yq-frog-gate-number" aria-hidden="true">{index + 1}</span>
                  </div>
                );
              })}
              <div
                ref={frogRef}
                className={`yq-frog-avatar${isJumping ? " is-jumping" : ""}`}
                style={{ bottom: `${frogBottom}px` }}
                role="img"
                aria-label={`${displayName || "Your"} progress: ${xp.toLocaleString()} XP`}
              >
                <span className="yq-progress-marker-photo" aria-hidden="true">
                  <img
                    src={avatarSrc}
                    alt=""
                    loading="eager"
                    onError={() => setAvatarFailed(true)}
                  />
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
          : stops.length ? <><CheckCircle2 size={16} aria-hidden="true" /><span><strong>All milestones unlocked!</strong> You're a superstar!</span></>
          : <span>Keep earning XP and your milestones will appear here.</span>}
      </div>
    </article>
  );
}

export default FrogMilestoneTrack;
