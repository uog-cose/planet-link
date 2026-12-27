import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Crosshair, Flag, LockKeyhole, Target, Trophy, Users } from "lucide-react";
import { avatarAsset } from "./QuestArt";
import { layoutTrackStops, useElementSize } from "./trackLayout";
import "./GroupFrogMilestoneTrack.css";

export type GroupMilestone = {
  name?: string | null;
  xp?: number | string | null;
  prize?: string | null;
  unlocked?: boolean;
};

export type GroupMember = {
  id?: number | string | null;
  gamertag?: string | null;
  avatar?: string | null;
  avatarImageUrl?: string | null;
};

export function GroupMemberAvatar({
  member,
  className = "",
}: {
  member: GroupMember;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  const fallback = avatarAsset(member?.avatar);
  const src = failed ? fallback : member?.avatarImageUrl || fallback;
  return (
    <img
      className={className}
      src={src}
      alt=""
      loading="eager"
      onError={() => setFailed(true)}
    />
  );
}

export type GroupRung = {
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
  groupName: string;
  currentXp: number;
  milestones: readonly GroupMilestone[];
  members?: readonly GroupMember[];
  rungs: readonly GroupRung[];
};

type BaseStop = {
  kind: "milestone" | "rung";
  name: string;
  threshold: number;
  prize: string;
  key: string;
  unlockedHint: boolean;
  side?: "left" | "right";
};
type Stop = BaseStop & { bottom: number };

const TRACK_TOP_PADDING = 76;
const TRACK_BOTTOM_PADDING = 82;

function toNonNegativeNumber(value: unknown): number {
  const parsed = typeof value === "number" || typeof value === "string" ? Number(value) : 0;
  return Number.isFinite(parsed) ? Math.max(0, parsed) : 0;
}

function formatXp(value: number): string {
  return Math.round(value).toLocaleString();
}

/**
 * A read-only team progression track. All XP thresholds and milestone copy are
 * supplied by the dashboard API; this component never creates or persists XP.
 */
export function GroupFrogMilestoneTrack({
  groupName,
  currentXp,
  milestones,
  members = [],
  rungs = [],
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const squadRef = useRef<HTMLDivElement>(null);
  const [viewportRef, viewportSize] = useElementSize<HTMLDivElement>();
  const previousXpRef = useRef(toNonNegativeNumber(currentXp));
  const [isJumping, setIsJumping] = useState(false);
  const xp = toNonNegativeNumber(currentXp);

  const baseStops = useMemo<BaseStop[]>(() => {
    const milestoneStops = (Array.isArray(milestones) ? milestones : [])
      .map((milestone, index) => ({
        kind: "milestone" as const,
        name: String(milestone?.name || `Milestone ${index + 1}`).trim(),
        threshold: toNonNegativeNumber(milestone?.xp),
        prize: String(milestone?.prize || "").trim(),
        key: `milestone-${String(milestone?.name || "milestone")}-${toNonNegativeNumber(milestone?.xp)}-${index}`,
        unlockedHint: false,
      }))
      .filter((milestone) => milestone.threshold > 0 && milestone.name.length > 0);
    const rungStops = (Array.isArray(rungs) ? rungs : [])
      .filter((rung) => rung && rung.active !== false)
      .map((rung, index) => {
        const threshold = toNonNegativeNumber(rung?.xp);
        const bonus = toNonNegativeNumber(rung?.bonusXp);
        const rewardName = String(rung?.rewardName || "").trim();
        const details = [
          rewardName,
          bonus > 0 ? `+${formatXp(bonus)} bonus XP` : "",
        ].filter(Boolean);
        return {
          kind: "rung" as const,
          name: String(rung?.name || `Rung ${index + 1}`).trim(),
          threshold,
          prize: details.join(" · "),
          key: `rung-${String(rung?.id ?? index)}-${threshold}`,
          unlockedHint: Boolean(rung?.unlocked),
        };
      })
      .filter((rung) => rung.threshold > 0 && rung.name.length > 0)
      .sort((a, b) => a.threshold - b.threshold)
      .map((rung, index) => ({
        ...rung,
        side: (index % 2 === 0 ? "left" : "right") as "left" | "right",
      }));
    return [...milestoneStops, ...rungStops].sort((a, b) =>
      a.threshold !== b.threshold
        ? a.threshold - b.threshold
        : a.kind === b.kind
          ? 0
          : a.kind === "milestone"
            ? -1
            : 1,
    );
  }, [milestones, rungs]);

  const { stops, trackHeight } = useMemo(
    () =>
      layoutTrackStops(baseStops, {
        viewportHeight: viewportSize.height,
        viewportWidth: viewportSize.width,
        top: TRACK_TOP_PADDING,
        bottom: TRACK_BOTTOM_PADDING,
        fallbackViewportHeight: 410,
      }),
    [baseStops, viewportSize.height, viewportSize.width],
  );

  const maxThreshold = stops[stops.length - 1]?.threshold || 1;
  const squadBottom = useMemo(() => {
    if (!stops.length) return TRACK_BOTTOM_PADDING;
    for (let index = 0; index < stops.length; index += 1) {
      const next = stops[index];
      if (xp < next.threshold) {
        const previous = index > 0 ? stops[index - 1] : null;
        const previousXp = previous?.threshold ?? 0;
        const previousBottom = previous?.bottom ?? TRACK_BOTTOM_PADDING;
        const fraction = (xp - previousXp) / (next.threshold - previousXp);
        return previousBottom + fraction * (next.bottom - previousBottom);
      }
    }
    // At an exact duplicate threshold, place the squad beyond every gate
    // unlocked at that same threshold. XP above the final gate stays at the top.
    return stops[stops.length - 1].bottom;
  }, [stops, xp]);
  const players = useMemo(
    () => (Array.isArray(members) ? members.filter(Boolean) : []),
    [members],
  );
  const visiblePlayers = players.slice(0, 4);
  const extraPlayers = Math.max(0, players.length - visiblePlayers.length);
  const playerNames = players
    .map((member) => String(member.gamertag || "").trim())
    .filter(Boolean);
  const unlockedCount = stops.filter((stop) => xp >= stop.threshold).length;
  const nextStop = stops.find((stop) => xp < stop.threshold);
  const progressPercent = stops.length ? Math.min(100, Math.round((xp / maxThreshold) * 100)) : 0;

  const centerOnSquad = useCallback((behavior?: ScrollBehavior) => {
    const viewport = scrollRef.current;
    const squad = squadRef.current;
    if (!viewport || !squad) return;
    const target = squad.offsetTop - viewport.clientHeight * 0.62;
    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    viewport.scrollTo({
      top: Math.max(0, Math.min(target, viewport.scrollHeight - viewport.clientHeight)),
      behavior: behavior || (reducedMotion ? "auto" : "smooth"),
    });
  }, []);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => centerOnSquad("auto"));
    return () => window.cancelAnimationFrame(frame);
  }, [centerOnSquad, xp, trackHeight, squadBottom]);

  useEffect(() => {
    if (previousXpRef.current === xp) return;
    previousXpRef.current = xp;
    setIsJumping(true);
    const timeout = window.setTimeout(() => setIsJumping(false), 900);
    return () => window.clearTimeout(timeout);
  }, [xp]);

  return (
    <section className="yq-group-frog" aria-label={`${groupName} group quest map`}>
      {/* <div className="yq-group-frog-banner">
        <span aria-hidden="true">🦊 🐸 🐼</span>
        <strong>{groupName} Team Quest</strong>
      </div> */}

      {/* <div className="yq-group-frog-heading">
        <div>
          <span className="yq-kid-eyebrow"><Target size={14} aria-hidden="true" /> GROUP QUEST MAP</span>
          <h3>Climb the trail together</h3>
        </div>
        <span className="yq-group-frog-count">
          {stops.length ? `${unlockedCount}/${stops.length} unlocked` : "Not configured"}
        </span>
      </div> */}

      {stops.length > 0 ? (
        <>
          <div className="yq-group-frog-stats" aria-label={`${formatXp(xp)} group XP, ${progressPercent}% of the configured milestone track`}>
            {/* <span><strong>{formatXp(xp)}</strong> group XP</span> */}
            {/* <span><strong>{progressPercent}%</strong> of milestone track</span> */}
          </div>
          <div className="yq-group-frog-viewport" ref={viewportRef}>
            <button
              type="button"
              className="yq-group-frog-recenter"
              onClick={() => centerOnSquad()}
              aria-label="Center the view on your team"
            >
              <Crosshair size={15} /> <span>Find team</span>
            </button>
            <div
              className="yq-group-frog-scroll"
              ref={scrollRef}
              tabIndex={0}
              aria-label="Scrollable group milestone track"
            >
              <div className="yq-group-frog-track" style={{ height: `${trackHeight}px` }}>
                <div className="yq-group-frog-lane" aria-hidden="true" />
                <div className="yq-group-frog-start" style={{ bottom: `${TRACK_BOTTOM_PADDING - 8}px` }}>
                  <span aria-hidden="true">🚦</span><strong>TEAM START</strong><small>0 XP</small>
                </div>
                {stops.map((stop, index) => {
                  const isUnlocked = xp >= stop.threshold || (stop.kind === "rung" && stop.unlockedHint);
                  return (
                    <div
                      className={`yq-group-frog-gate${stop.kind === "rung" ? ` is-rung is-rung-${stop.side || "left"}` : ""}${isUnlocked ? " is-unlocked" : ""}`}
                      key={stop.key}
                      role="group"
                      style={{ bottom: `${stop.bottom}px` }}
                      title={stop.prize ? `${stop.name} — ${stop.prize}` : stop.name}
                      aria-label={`${stop.kind === "rung" ? "Rung: " : ""}${stop.name}, ${formatXp(stop.threshold)} group XP, ${isUnlocked ? "unlocked" : "locked"}`}
                    >
                      <span className="yq-group-frog-gate-icon" aria-hidden="true">
                        {isUnlocked ? <CheckCircle2 size={17} /> : <LockKeyhole size={16} />}
                      </span>
                      <span className="yq-group-frog-gate-copy">
                        <strong>{stop.name}</strong>
                        {stop.prize ? <small>{stop.prize}</small> : null}
                      </span>
                      <strong className="yq-group-frog-gate-xp">{formatXp(stop.threshold)} XP</strong>
                      {stop.kind === "rung" ? (
                        <span className="yq-group-frog-rung-badge" aria-hidden="true"><Flag size={12} /></span>
                      ) : (
                        <span className="yq-group-frog-gate-number" aria-hidden="true">{index + 1}</span>
                      )}
                    </div>
                  );
                })}
                <div
                  ref={squadRef}
                  className={`yq-group-frog-squad${isJumping ? " is-jumping" : ""}`}
                  style={{ bottom: `${squadBottom}px` }}
                  role="img"
                  aria-label={`Team position: ${formatXp(xp)} group XP${playerNames.length ? ` — ${playerNames.join(", ")}` : ""}`}
                >
                  <div className="yq-group-squad-stack">
                    {visiblePlayers.length > 0 ? (
                      visiblePlayers.map((member, index) => (
                        <span
                          className="yq-group-squad-member"
                          key={member.id ?? `${member.gamertag || "member"}-${index}`}
                          title={member.gamertag || "Group member"}
                        >
                          <GroupMemberAvatar member={member} />
                        </span>
                      ))
                    ) : (
                      <span className="yq-group-squad-member yq-group-squad-fallback">
                        <Users size={18} aria-hidden="true" />
                      </span>
                    )}
                    {extraPlayers > 0 && (
                      <span className="yq-group-squad-member yq-group-squad-more">
                        +{extraPlayers}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div className="yq-group-frog-footer" aria-live="polite">
            {nextStop ? (
              <><Trophy size={16} aria-hidden="true" /><span><strong>{formatXp(nextStop.threshold - xp)} XP to go</strong> until {nextStop.name}</span></>
            ) : (
              <><CheckCircle2 size={16} aria-hidden="true" /><span><strong>Every group milestone unlocked!</strong> Brilliant teamwork!</span></>
            )}
          </div>
        </>
      ) : (
        <div className="yq-group-frog-empty">
          <div className="yq-group-frog-empty-squad" aria-hidden="true">
            {players.length > 0 ? (
              players.slice(0, 3).map((member, index) => (
                <span key={member.id ?? `${member.gamertag || "member"}-${index}`}>
                  <GroupMemberAvatar member={member} />
                </span>
              ))
            ) : (
              <span><Users size={20} /></span>
            )}
          </div>
          <div>
            <strong>Your team adventure is ready!</strong>
            <p>Your youth worker or administrator has not configured any group milestones yet. Your group's XP is still being tracked.</p>
          </div>
        </div>
      )}
    </section>
  );
}


export default GroupFrogMilestoneTrack;
