import {
  lazy,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Flame,
  Gamepad2,
  Gift,
  MapPinned,
  ShieldAlert,
  Sparkles,
  Star,
  Users,
  WifiOff,
  CheckCircle2,
  LockKeyhole,
  CalendarCheck,
  Zap,
} from "lucide-react";
import { useDashboardData } from "../../hooks/useDashboardData";
import { useLiveDashboard } from "../../hooks/useLiveDashboard";
import { Card, Pill } from "../../components/ui";
import { Loading } from "../../components/feedback/Loading";
import { PointsQrCard } from "../../components/points/PointsQrCard";
import { FrogMilestoneTrack } from "../../components/FrogMilestoneTrack";
import {
  GroupFrogMilestoneTrack,
  GroupMemberAvatar,
} from "../../components/GroupFrogMilestoneTrack";
import { AttendanceAdventure } from "../../components/attendance/AttendanceAdventure";
import { SkillTree } from "../../components/SkillTree";
import { t } from "../../i18n";

const EventMap = lazy(() =>
  import("../../components/EventMap").then((module) => ({
    default: module.EventMap,
  })),
);

function Countdown({
  until,
  prefix = "Ends in",
}: {
  until?: string | null;
  prefix?: string;
}) {
  const [label, setLabel] = useState("");
  useEffect(() => {
    const tick = () => {
      if (!until) return setLabel("");
      const ms = new Date(until).getTime() - Date.now();
      if (ms <= 0) return setLabel("Ending now");
      const totalMinutes = Math.ceil(ms / 60000);
      const d = Math.floor(totalMinutes / 1440);
      const h = Math.floor((totalMinutes % 1440) / 60);
      const m = totalMinutes % 60;
      // Use days for long windows; show the more useful hours/minutes for anything under a day.
      setLabel(
        d >= 1
          ? `${prefix} ${d}d${h ? ` ${h}h` : ""}`
          : `${prefix} ${h ? `${h}h` : ""}${h && m ? " " : ""}${m ? `${m}m` : "<1m"}`,
      );
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [until, prefix]);
  return label ? <Pill icon={Clock}>{label}</Pill> : null;
}

export function YouthDashboard() {
  const { data, error, refresh } = useDashboardData();
  const [offline, setOffline] = useState(!navigator.onLine);
  const [activeTheme, setActiveTheme] = useState<string>(
    () => document.documentElement.dataset.theme || "meadow",
  );
  const [eventSection, setEventSection] = useState<HTMLElement | null>(null);
  const [eventMapVisible, setEventMapVisible] = useState(false);
  const ready = useRef(false);

  useEffect(() => {
    if (!eventSection || eventMapVisible) return;
    if (typeof IntersectionObserver === "undefined") {
      setEventMapVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setEventMapVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "500px 0px" },
    );
    observer.observe(eventSection);
    return () => observer.disconnect();
  }, [eventSection, eventMapVisible]);

  useEffect(() => {
    const on = () => setOffline(false),
      off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  useLiveDashboard("dashboard", refresh, undefined, Boolean(data));

  // React to Theme Studio previews immediately, and to the saved programme theme
  // applied after authentication/navigation. This keeps the dashboard artwork in sync.
  useEffect(() => {
    const syncTheme = (event?: Event) => {
      const detail = (event as CustomEvent<{ theme?: string }> | undefined)
        ?.detail;
      let stored = "";
      try {
        stored = localStorage.getItem("yq-active-theme") || "";
      } catch {}
      const candidate =
        detail?.theme ||
        document.documentElement.dataset.theme ||
        stored ||
        "meadow";
      const resolved = [
        "space",
        "cleaning",
        "music",
        "arts",
        "games",
        "meadow",
        "sunrise",
        "ocean",
        "twilight",
      ].includes(candidate)
        ? candidate
        : "meadow";
      // applyTheme() dispatches this event. The listener must never call applyTheme()
      // again, or it recursively dispatches itself and can lock the UI.
      setActiveTheme(resolved);
    };
    syncTheme();
    window.addEventListener("yq-theme-applied", syncTheme);
    return () => window.removeEventListener("yq-theme-applied", syncTheme);
  }, []);

  useEffect(() => {
    if (!data || ready.current) return;
    ready.current = true;
    const frame = window.requestAnimationFrame(() =>
      window.dispatchEvent(
        new CustomEvent("yq-page-ready", {
          detail: { route: "youth-dashboard" },
        }),
      ),
    );
    return () => window.cancelAnimationFrame(frame);
  }, [data]);

  const remainingAttempts = (x: any) => {
    if (
      x?.attemptsRemaining != null &&
      Number.isFinite(Number(x.attemptsRemaining))
    )
      return Math.max(0, Number(x.attemptsRemaining));
    if (x?.retries != null && x?.attemptsUsed != null)
      return Math.max(0, Number(x.retries) - Number(x.attemptsUsed));
    return null;
  };

  const activeAssignedGames = useMemo(
    () =>
      (data?.challenges || []).filter(
        (x: any) => x.status === "live" || x.status === "upcoming",
      ),
    [data],
  );
  const assignedGameCount = activeAssignedGames.length;

  const next = useMemo(() => {
    const active = [...activeAssignedGames];
    return (
      active.sort((a: any, b: any) => {
        const aEnd = a.endAt
          ? new Date(a.endAt).getTime()
          : Number.POSITIVE_INFINITY;
        const bEnd = b.endAt
          ? new Date(b.endAt).getTime()
          : Number.POSITIVE_INFINITY;
        if (aEnd !== bEnd) return aEnd - bEnd;
        return (
          new Date(a.startAt || 0).getTime() -
          new Date(b.startAt || 0).getTime()
        );
      })[0] || null
    );
  }, [data]);
  if (!data)
    return error ? (
      <div className="page">
        <Card className="error-card">
          <strong>{error}</strong>
          <button className="btn btn-secondary" onClick={() => refresh()}>
            Try again
          </button>
        </Card>
      </div>
    ) : (
      <Loading />
    );

  const target = Math.max(
    1,
    Number(
      data.programme?.target_xp ||
        data.programme?.theme_config?.questChampionXp ||
        500000,
    ),
  );
  const rewardAvailable = Boolean(data.rewardAvailable);
  const behaviourAlerts = Array.isArray(data.behaviour?.active)
    ? data.behaviour.active
    : [];
  const yellowCardsToday = Number(data.behaviour?.yellowCountToday || 0);
  // Young people see the current event, or the next upcoming event.
  // Other future events remain visible as informational grey pins.
  const event = data.currentEvent || data.nextEvent || null;
  const selectedEventId = event?.id;
  const mapEvents = (data.events || [])
    .filter(
      (x: any) =>
        !["ended", "cancelled"].includes(String(x.status || "").toLowerCase()),
    )
    .filter((x: any) => !x.endAt || Date.parse(x.endAt) > Date.now())
    .map((x: any) => ({
      ...x,
      future: x.status === "scheduled" && x.id !== selectedEventId,
    }));
  const firstName =
    String(data.profile?.gamertag || "")
      .trim()
      .split(/\s+/)[0] || "there";

  const themedArtwork = [
    "space",
    "cleaning",
    "music",
    "arts",
    "games",
  ].includes(activeTheme);
  const dashboardStyle = {
    "--theme-bg-image": themedArtwork
      ? `url("/quest-media/themes/backgrounds/${activeTheme}-background.jpg")`
      : `url("/quest-media/graphics/youth-dashboard-bg.png")`,
    "--theme-banner-image": themedArtwork
      ? `url("/quest-media/themes/banners/${activeTheme}-banner.jpg")`
      : "none",
  } as CSSProperties;

  const team = (data.groups || [])[0];
  // Group milestones are configured against this group’s collective XP, not the
  // profile-level aggregate (which may combine contributions across groups).
  const teamXpValue = Number(team?.xp ?? data.profile?.groupXp ?? 0);
  const teamXp = Number.isFinite(teamXpValue) ? Math.max(0, teamXpValue) : 0;
  const teamTarget = Math.max(1, Number(team?.targetXp || target));
  const teamAverageXp = Number(team?.averageXpPerMember ?? 0);
  const teamProgress = Math.max(
    0,
    Math.min(100, Number(team?.progress ?? (teamAverageXp / teamTarget) * 100)),
  );
  const teamMilestones = Array.isArray(team?.milestones)
    ? [...team.milestones].sort(
        (a: any, b: any) => Number(a.xp || 0) - Number(b.xp || 0),
      )
    : [];
  const teamMembers = Array.isArray(team?.members) ? team.members : [];

  return (
    <div
      className="youth-page youth-dashboard-v3"
      data-active-theme={activeTheme}
      style={dashboardStyle}
    >
      <main className="page yq-kid-home">
        {offline && (
          <div className="yq-kid-offline">
            <WifiOff size={18} />
            <span>
              <strong>You're offline!</strong> Your progress will refresh when
              you're back.
            </span>
          </div>
        )}

        <section className="yq-kid-hero">
          <div className="yq-kid-hero-copy">
            {/* <span className="yq-kid-kicker">
            </span> */}
            <h1>Hey, {firstName}!</h1>
            <p>Ready for your next little win?</p>
            {(behaviourAlerts.length > 0 || yellowCardsToday > 0) && (
              <div className="yq-kid-behaviour-alerts" role="status">
                {behaviourAlerts.map((item: any) => (
                  <div
                    key={`penalty-${item.id}`}
                    className={`yq-kid-behaviour-alert ${item.cardType === "yellow" ? "warning" : "danger"}`}
                  >
                    <span className="yq-kid-behaviour-alert-icon">
                      {item.cardType === "yellow" ? (
                        <AlertTriangle size={20} />
                      ) : (
                        <ShieldAlert size={20} />
                      )}
                    </span>
                    <div className="yq-kid-behaviour-alert-copy">
                      <strong>
                        {item.autoEscalated ? "Red Card" : item.cardTypeLabel} · Level {item.level} —{" "}
                        {item.restrictionLabel}
                      </strong>
                      <span>{item.message}</span>
                      {item.requiredRestorative && (
                        <small
                          className={
                            item.restorativeStatus === "completed" ? "done" : ""
                          }
                        >
                          {item.restorativeStatus === "completed"
                            ? "1-to-1 completed — ask a youth worker to unlock your account."
                            : "1-to-1 with a youth worker still needed."}
                        </small>
                      )}
                    </div>
                  </div>
                ))}
                {yellowCardsToday > 0 && (
                  <div className="yq-kid-behaviour-alert warning">
                    <span className="yq-kid-behaviour-alert-icon">
                      <AlertTriangle size={20} />
                    </span>
                    <div className="yq-kid-behaviour-alert-copy">
                      <strong>Yellow card warning</strong>
                      <span>
                        {yellowCardsToday === 1
                          ? "You received a yellow card today."
                          : `You have ${yellowCardsToday} yellow cards today.`}{" "}
                        A second yellow in the same session becomes a Level 2
                        card.
                      </span>
                    </div>
                  </div>
                )}
              </div>
            )}
            <div className="yq-kid-hero-actions">
              {next ? (
                <Link
                  className="yq-kid-button yq-kid-button-main"
                  to={
                    next.kind === "drawing"
                      ? `/drawings?assignmentId=${next.assignmentId}`
                      : `/games?play=${next.assignmentId}`
                  }
                >
                  <Gamepad2 size={19} />
                  {next.status === "live"
                    ? "Play your challenge"
                    : "See your next challenge"}
                  <ArrowRight size={17} />
                </Link>
              ) : (
                <Link className="yq-kid-button yq-kid-button-main" to="/games">
                  <Gamepad2 size={19} />
                  Find an adventure
                  <ArrowRight size={17} />
                </Link>
              )}
              {rewardAvailable && (
                <Link
                  className="yq-kid-button yq-kid-button-light"
                  to="/rewards"
                >
                  <Gift size={18} />
                  Open your mystery box
                </Link>
              )}
            </div>
          </div>
          <div
            className={`yq-kid-hero-art yq-kid-art-${activeTheme}`}
            aria-hidden="true"
          >
            {themedArtwork ? (
              <img
                src={`/quest-media/themes/theme-icons/${activeTheme}/${activeTheme}-icon.png`}
                alt=""
                onError={(event) => {
                  event.currentTarget.onerror = null;
                  event.currentTarget.src =
                    "/quest-media/graphics/login-kids-reference.png";
                }}
              />
            ) : (
              <img
                src="/quest-media/graphics/login-kids-reference.png"
                alt=""
              />
            )}
            <span className="yq-kid-spark yq-kid-spark-one"></span>
            {/* <span className="yq-kid-spark yq-kid-spark-two">
              <Star size={18} />
            </span> */}
          </div>
        </section>

        <section className="yq-kid-score-grid" aria-label="Your progress">
          <FrogMilestoneTrack
            currentXp={Number(data.profile?.currentXp ?? 0)}
            awards={Array.isArray(data.awards) ? data.awards : []}
            rungs={Array.isArray(data.levelRungs) ? data.levelRungs : []}
            avatar={data.profile?.avatar}
            avatarImageUrl={data.profile?.avatarImageUrl}
            playerName={firstName}
            milestoneCount={Number(data.profile?.milestoneNumber ?? 0)}
            milestoneColor={data.profile?.milestoneColor}
          />
          <article className="yq-kid-score-card yq-kid-score-team">
            <div className="yq-kid-score-top">
              <span
                className="yq-kid-score-icon yq-group-heading-icon"
                aria-hidden="true"
              >
                {teamMembers.length > 0 ? (
                  teamMembers
                    .slice(0, 2)
                    .map((member: any, index: number) => (
                      <GroupMemberAvatar
                        key={
                          member.id ?? `${member.gamertag || "member"}-${index}`
                        }
                        member={member}
                      />
                    ))
                ) : (
                  <Users size={19} />
                )}
              </span>
              <span className="yq-kid-chip">{team?.name || "Your team"}</span>
            </div>
            <strong className="yq-kid-big-number">
              {teamAverageXp.toLocaleString(undefined, {
                maximumFractionDigits: 1,
              })}
            </strong>
            {/* <p className="yq-kid-team-total">
              {teamXp.toLocaleString()} total group XP · {team?.eligibleMembers ?? 0} eligible players
            </p> */}
            {/* <div
              className="yq-kid-bar"
              role="progressbar"
              aria-label="Average XP per eligible team member progress"
              aria-valuemin={0}
              aria-valuemax={teamTarget}
              aria-valuenow={Math.min(teamAverageXp, teamTarget)}
              aria-valuetext={`${teamAverageXp.toLocaleString(undefined, { maximumFractionDigits: 1 })} average XP per eligible member, ${Math.round(teamProgress)}% complete`}
            >
              <span style={{ width: `${teamProgress}%` }} />
            </div> */}
            {/* <div className="yq-kid-bar-labels">
              <span>Average XP goal per player</span>
              <span>{Math.round(teamProgress)}% complete</span>
            </div> */}
            {/* <div className="yq-kid-next-prize">
              <LockKeyhole size={15} />
              <span>
                {team?.eligibleMembers
                  ? `Average ${Math.round(Number(team.averageXpPerMember || 0)).toLocaleString()} XP per eligible member · ${team.eligibleMembers} counted.`
                  : "Your group's competitive ranking appears when it meets the minimum team size."}
              </span>
            </div> */}

            <GroupFrogMilestoneTrack
              groupName={String(team?.name || "Your team")}
              currentXp={teamXp}
              milestones={teamMilestones}
              members={teamMembers}
              rungs={Array.isArray(team?.rungs) ? team.rungs : []}
            />
          </article>
        </section>

        <SkillTree skills={Array.isArray(data.skills) ? data.skills : []} />

        <section className="yq-kid-two-column">
          <article className="yq-kid-panel yq-kid-challenge-panel">
            <div className="yq-kid-panel-heading">
              <span className="yq-kid-panel-icon">
                <Gamepad2 size={24} />
              </span>
              <div>
                {/* <span className="yq-kid-eyebrow">READY WHEN YOU ARE</span> */}
                <h2>{next?.title || "Your next challenge"}</h2>
              </div>
            </div>
            {next ? (
              <>
                <p className="yq-kid-panel-description">
                  {next.description ||
                    "A new challenge is waiting for you. Give it a go!"}
                </p>
                <div className="yq-kid-meta">
                  <span>{next.gameType || next.kind || "Challenge"}</span>
                  {remainingAttempts(next) != null && (
                    <span>
                      {remainingAttempts(next)}{" "}
                      {Number(remainingAttempts(next)) === 1 ? "try" : "tries"}{" "}
                      left
                    </span>
                  )}
                  {next.endAt && <Countdown until={next.endAt} />}
                </div>
                <Link
                  className="yq-kid-button yq-kid-button-main yq-kid-full-button"
                  to={
                    next.kind === "drawing"
                      ? `/drawings?assignmentId=${next.assignmentId}`
                      : `/games?play=${next.assignmentId}`
                  }
                >
                  {next.status === "live" ? "Let’s play!" : "See challenge"}
                  <ArrowRight size={17} />
                </Link>
                <div className="yq-kid-small-note">
                  You have {assignedGameCount}{" "}
                  {assignedGameCount === 1 ? "challenge" : "challenges"} waiting
                  for you.
                </div>
              </>
            ) : (
              <div className="yq-kid-empty">
                <Gamepad2 size={32} />
                <h3>All caught up!</h3>
                <p>Your next challenge will appear here when it's ready.</p>
                <Link className="yq-kid-button yq-kid-button-main" to="/games">
                  Explore games
                  <ArrowRight size={16} />
                </Link>
              </div>
            )}
          </article>

          {/* <AttendanceAdventure
            assignedDays={data.onsiteAttendanceStreak?.assignedDays}
            last7={data.attendanceStats?.last7}
            attendanceHistory={data.activityTabs?.attendance || []}
            currentStreak={data.onsiteAttendanceStreak?.current ?? data.profile?.streak ?? 0}
            currentMultiplier={data.onsiteAttendanceStreak?.currentMultiplier ?? 1}
            nextMilestone={data.onsiteAttendanceStreak?.nextMilestone ?? null}
            milestoneWithinDays={data.onsiteAttendanceStreak?.milestoneWithinDays ?? null}
            baseXp={data.onsiteAttendanceStreak?.baseXp ?? 0}
            rules={data.onsiteAttendanceStreak?.rules}
            todayAttended={Boolean(data.onsiteAttendanceStreak?.hasAttendedToday)}
          /> */}
          <AttendanceAdventure
            assignedDays={data.onsiteAttendanceStreak?.assignedDays}
            last7={data.attendanceStats?.last7}
            attendanceHistory={
              data.attendanceHistory || data.activityTabs?.attendance || []
            }
            currentStreak={
              data.onsiteAttendanceStreak?.current ?? data.profile?.streak ?? 0
            }
            currentMultiplier={
              data.onsiteAttendanceStreak?.currentMultiplier ?? 1
            }
            nextMilestone={data.onsiteAttendanceStreak?.nextMilestone ?? null}
            milestoneWithinDays={
              data.onsiteAttendanceStreak?.milestoneWithinDays ?? null
            }
            baseXp={data.onsiteAttendanceStreak?.baseXp ?? 0}
            rules={data.onsiteAttendanceStreak?.rules}
            todayAttended={Boolean(
              data.onsiteAttendanceStreak?.hasAttendedToday,
            )}
            assignedRewards={data.rewardCards ?? []}
            avatar={data.profile?.avatar}
            avatarImageUrl={data.profile?.avatarImageUrl}
          />
        </section>

        <section className="yq-kid-event-row" ref={setEventSection}>
          {event ? (
            <article className="yq-kid-panel">
              <div className="yq-kid-panel-heading">
                <span className="yq-kid-panel-icon">
                  <MapPinned size={24} />
                </span>
                <div>
                  <span className="yq-kid-eyebrow">
                    {data.currentEvent
                      ? "HAPPENING NOW"
                      : data.nextEvent
                        ? "UP NEXT · DON'T MISS IT"
                        : "SOMETHING TO LOOK FORWARD TO"}
                  </span>
                  <h2>{event.title}</h2>
                </div>
              </div>
              <p className="yq-kid-panel-description">
                {event.locationName || t("eventDetails")}
              </p>
              {(data.currentEvent || data.nextEvent) && (
                <p className="yq-kid-small-note">
                  {data.currentEvent
                    ? "When you arrive, ask a youth worker to show you the attendance QR code and scan it once."
                    : "Coming up soon — remember to scan the attendance QR code when you arrive to earn your onsite XP."}
                </p>
              )}
              {eventMapVisible ? (
                <Suspense
                  fallback={
                    <div className="yq-kid-map-placeholder" role="status">
                      Loading map…
                    </div>
                  }
                >
                  <EventMap
                    value={event}
                    events={mapEvents}
                    onDirections={() =>
                      event.directionsUrl &&
                      window.open(
                        event.directionsUrl,
                        "_blank",
                        "noopener,noreferrer",
                      )
                    }
                  />
                </Suspense>
              ) : (
                <div className="yq-kid-map-placeholder" role="status">
                  Loading map…
                </div>
              )}
            </article>
          ) : (
            <article className="yq-kid-panel yq-kid-event-empty">
              <CalendarCheck size={32} />
              {/* <span className="yq-kid-eyebrow">UPCOMING FUN</span> */}
              <h2>No events just yet</h2>
              <p>When something fun is planned, you’ll find it here.</p>
            </article>
          )}
        </section>
        <section className="yq-kid-qr">
          <PointsQrCard
            avatar={data.profile.avatar}
            tier={data.profile.milestoneTier}
          />
        </section>
      </main>
    </div>
  );
}
