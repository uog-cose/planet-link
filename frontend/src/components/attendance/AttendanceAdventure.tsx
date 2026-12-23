import { useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  CalendarDays, Check, Flame, Gift, Sparkles, Star, X, Zap,
} from "lucide-react";
import { avatarAsset } from "../QuestArt";
import "./AttendanceAdventure.css";

type AttendanceRecord = {
  attendance_date?: string;
  attended_at?: string;
};

type AssignedReward = {
  id: number | string;
  name: string;
  description?: string;
  awardCount?: number;
  endAt?: string | null;
};

type AttendanceAdventureProps = {
  assignedDays?: unknown;
  last7?: unknown;
  attendanceHistory?: AttendanceRecord[];
  currentStreak?: number;
  currentMultiplier?: number;
  nextMilestone?: {
    events?: number;
    days?: number;
    multiplier?: number;
  } | null;
  milestoneWithinDays?: number | null;
  baseXp?: number;
  rules?: unknown;
  todayAttended?: boolean;
  assignedRewards?: AssignedReward[];
  avatar?: string | null;
  avatarImageUrl?: string | null;
};

type DayState = "attended" | "missed" | "today" | "upcoming";
type Point = { x: number; y: number };

type JourneySession = {
  key: string;
  date: Date;
  dayIndex: number;
  weekOffset: number;
  isWeekStart: boolean;
  didAttend: boolean;
  isToday: boolean;
  state: DayState;
};

// The scrollable journey covers past weeks, this week and upcoming weeks.
const PAST_WEEKS = 5;
const FUTURE_WEEKS = 2;
const STOP_GAP = 62;
const TRACK_PAD_TOP = 80;
const TRACK_PAD_BOTTOM = 48;

function dateKey(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function parseDate(value?: string) {
  if (!value) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return null;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 12);
  return dateKey(date) === `${match[1]}-${match[2]}-${match[3]}` ? date : null;
}

function addDays(date: Date, amount: number) {
  const result = new Date(date.getFullYear(), date.getMonth(), date.getDate(), 12);
  result.setDate(result.getDate() + amount);
  return result;
}

function mondayOf(date: Date) {
  return addDays(date, -((date.getDay() + 6) % 7));
}

function shortDate(date: Date) {
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(date);
}

function weekdayShort(date: Date) {
  return new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(date);
}

function weekdayLong(date: Date) {
  return new Intl.DateTimeFormat(undefined, { weekday: "long" }).format(date);
}

function multiplier(value: number) {
  const n = Number.isFinite(value) && value > 0 ? value : 1;
  return `${Number.isInteger(n) ? n : Number(n.toFixed(2))}×`;
}

// Each curve segment depends only on its own two endpoints, so a prefix of
// the route is an exact prefix of the full route. Tangents leave each stop
// vertically so the trail winds like a switchback path and never crosses the
// labels sitting beside each stop. This lets the glowing completed trail line
// up perfectly with the remaining dashed trail.
function journeyPath(points: Point[]) {
  if (!points.length) return "";
  let d = `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}`;
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1];
    const b = points[i];
    const dy = b.y - a.y;
    const c1x = a.x;
    const c1y = a.y + dy * 0.5;
    const c2x = b.x;
    const c2y = b.y - dy * 0.5;
    d += ` C ${c1x.toFixed(2)} ${c1y.toFixed(2)}, ${c2x.toFixed(2)} ${c2y.toFixed(2)}, ${b.x.toFixed(2)} ${b.y.toFixed(2)}`;
  }
  return d;
}

function stateLabel(state: DayState, isToday: boolean) {
  if (state === "attended") return "Checked in";
  if (state === "missed") return "Missed";
  if (isToday) return "Today";
  return "Upcoming";
}

function weekChipLabel(weekOffset: number) {
  if (weekOffset === -1) return "Last week";
  if (weekOffset === 0) return "This week";
  if (weekOffset === 1) return "Next week";
  return "";
}

export function AttendanceAdventure({
  assignedDays,
  last7,
  attendanceHistory = [],
  currentMultiplier = 1,
  baseXp = 0,
  todayAttended = false,
  assignedRewards = [],
  avatar,
  avatarImageUrl,
}: AttendanceAdventureProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [avatarFailed, setAvatarFailed] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  const today = new Date();
  const todayKey = dateKey(today);
  const monday = mondayOf(today);

  // Database weekday numbers follow Python date.weekday(): Mon=0 .. Sun=6.
  const schedule = useMemo(
    () => new Set(
      Array.isArray(assignedDays)
        ? assignedDays.map(Number).filter(n => Number.isInteger(n) && n >= 0 && n <= 6)
        : []
    ),
    [assignedDays]
  );

  const attended = useMemo(() => {
    const dates = new Set<string>();
    attendanceHistory.forEach(record => {
      const date = parseDate(record.attendance_date)
        || parseDate(record.attended_at?.slice(0, 10));
      if (date) dates.add(dateKey(date));
    });
    // Retain the API's current-week fallback.
    const last7Flags = Array.isArray(last7) ? last7 : [];
    last7Flags.forEach((flag, index) => {
      if (flag && index >= 0 && index <= 6) dates.add(dateKey(addDays(monday, index)));
    });
    if (todayAttended) dates.add(todayKey);
    return dates;
  }, [attendanceHistory, last7, monday.getTime(), todayAttended, todayKey]);

  // Build a continuous chronological journey (oldest at the bottom, newest at
  // the top) using only the schedule days assigned in the database.
  const sessions = useMemo<JourneySession[]>(() => {
    const sortedDays = Array.from(schedule).sort((a, b) => a - b);
    if (!sortedDays.length) return [];
    const list: JourneySession[] = [];
    for (let offset = -PAST_WEEKS; offset <= FUTURE_WEEKS; offset++) {
      const start = addDays(monday, offset * 7);
      sortedDays.forEach((dayIndex, position) => {
        const date = addDays(start, dayIndex);
        const key = dateKey(date);
        const didAttend = attended.has(key);
        const isToday = key === todayKey;
        const state: DayState = didAttend
          ? "attended"
          : key < todayKey
            ? "missed"
            : isToday
              ? "today"
              : "upcoming";
        list.push({
          key,
          date,
          dayIndex,
          weekOffset: offset,
          isWeekStart: position === 0,
          didAttend,
          isToday,
          state,
        });
      });
    }
    return list;
  }, [schedule, monday.getTime(), attended, todayKey]);

  const currentWeekSessions = useMemo(
    () => sessions.filter(session => session.weekOffset === 0),
    [sessions]
  );
  const complete = currentWeekSessions.length > 0
    && currentWeekSessions.every(session => session.didAttend);

  // The current position: today's stop if scheduled, otherwise the next
  // upcoming stop this week, then the last attended stop this week.
  const currentGlobalIndex = useMemo(() => {
    if (!sessions.length) return -1;
    const todayIndex = sessions.findIndex(session => session.isToday);
    if (todayIndex >= 0) return todayIndex;
    const upcomingIndex = sessions.findIndex(
      session => session.weekOffset === 0 && session.state === "upcoming"
    );
    if (upcomingIndex >= 0) return upcomingIndex;
    const lastAttendedInWeek = sessions.reduce(
      (latest, session, index) =>
        session.weekOffset === 0 && session.didAttend ? index : latest,
      -1
    );
    if (lastAttendedInWeek >= 0) return lastAttendedInWeek;
    return sessions.findIndex(session => session.weekOffset === 0);
  }, [sessions]);

  const currentSession = sessions[currentGlobalIndex] ?? null;
  const currentKey = currentSession?.key ?? null;

  // Weekly streak = consecutive completed weeks, never consecutive days.
  const weekStreak = useMemo(() => {
    let count = 0;
    let cursor = monday;
    const isComplete = (start: Date) => {
      if (!schedule.size) return false;
      return Array.from(schedule).every(day => attended.has(dateKey(addDays(start, day))));
    };
    // An incomplete current week does not break the previous completed-week streak.
    if (!isComplete(cursor)) cursor = addDays(cursor, -7);
    for (let i = 0; i < 52 && isComplete(cursor); i++) {
      count++;
      cursor = addDays(cursor, -7);
    }
    return count;
  }, [monday.getTime(), schedule, attended]);

  const xpPerVisit = Math.round(Math.max(0, baseXp) * Math.max(1, currentMultiplier));
  const weekLabel = `${shortDate(monday)} – ${shortDate(addDays(monday, 6))}`;

  const selectedSession = sessions.find(session => session.key === selectedKey)
    ?? currentSession
    ?? null;

  const avatarSrc = avatarFailed
    ? avatarAsset(avatar)
    : avatarImageUrl || avatarAsset(avatar);

  // Winding vertical route: oldest stop at the bottom, newest at the top,
  // alternating left/right, with the goal chest above the top stop.
  const layout = useMemo(() => {
    const count = sessions.length;
    if (!count) {
      return {
        stops: [] as Point[],
        stopY: [] as number[],
        trailPath: "",
        progressPath: "",
        chest: { x: 84, y: 16 },
        height: 190,
      };
    }
    const height = TRACK_PAD_TOP + (count - 1) * STOP_GAP + TRACK_PAD_BOTTOM;
    const stops: Point[] = sessions.map((_, index) => {
      const fromTop = count - 1 - index;
      const yPx = TRACK_PAD_TOP + fromTop * STOP_GAP;
      // The top stop always sits on the left so the goal chest can stay on
      // the top-right for every schedule length.
      const x = fromTop % 2 === 0 ? 40 : 60;
      return { x, y: (yPx / height) * 100 };
    });
    const stopY = stops.map(point => (point.y / 100) * height);
    const oldest = stops[0];
    const start: Point = { x: oldest.x, y: ((height - 12) / height) * 100 };
    const chest: Point = { x: 84, y: (34 / height) * 100 };
    const allPoints = [start, ...stops, chest];
    const trailPath = journeyPath(allPoints);

    // Progress glow reaches the end of this week when complete, otherwise it
    // reaches the latest attended stop anywhere on the journey.
    const currentWeekEndIndex = sessions.reduce(
      (last, session, index) => (session.weekOffset === 0 ? index : last),
      -1
    );
    const lastAttendedIndex = sessions.reduce(
      (latest, session, index) => (session.didAttend ? index : latest),
      -1
    );
    const progressEndIndex = complete ? currentWeekEndIndex : lastAttendedIndex;
    const progressPath = progressEndIndex >= 0
      ? journeyPath(allPoints.slice(0, 2 + progressEndIndex))
      : "";
    return { stops, stopY, trailPath, progressPath, chest, height };
  }, [sessions, complete]);

  const scrollTargetForCurrent = (el: HTMLDivElement) => {
    if (currentGlobalIndex < 0) return 0;
    const y = layout.stopY[currentGlobalIndex] ?? 0;
    // If the current stop is already near the top of the viewport, keep the
    // chest and top of the route visible; otherwise centre the current stop.
    if (y <= el.clientHeight * 0.72) return 0;
    return Math.max(
      0,
      Math.min(y - el.clientHeight * 0.58, el.scrollHeight - el.clientHeight)
    );
  };

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = scrollTargetForCurrent(el);
  }, [currentGlobalIndex, layout]);

  const jumpToCurrent = () => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: scrollTargetForCurrent(el), behavior: "smooth" });
  };

  return (
    <article className="yq-kid-panel yq-attendance-adventure" aria-labelledby="attendance-adventure-title">
      <header className="yq-att-head">
        <div>
          <span className="yq-kid-eyebrow">ATTENDANCE QUEST</span>
          <h2 id="attendance-adventure-title">Your quest</h2>
        </div>
      </header>

      <section className="yq-att-route-panel" aria-label={`Attendance journey for the week of ${weekLabel}`}>
        <div className="yq-att-route-top">
          <div className="yq-att-week-nav" aria-label="Current week">
            <span className="yq-att-week-label">{weekLabel}</span>
            <button
              type="button"
              className="yq-att-current-week"
              onClick={jumpToCurrent}
            >
              This week
            </button>
          </div>
        </div>

        {sessions.length === 0 ? (
          <div className="yq-att-empty">
            <CalendarDays size={20} />
            <span>No attendance days are scheduled for you yet.</span>
          </div>
        ) : (
          <div className="yq-att-journey-wrap">
            <div
              className="yq-att-journey-scroll"
              ref={scrollRef}
              tabIndex={0}
              role="region"
              aria-label="Scrollable attendance journey from past weeks to upcoming weeks"
            >
              <div
                className="yq-att-map-canvas"
                style={{ height: layout.height }}
              >
                <svg
                  className="yq-att-map-svg"
                  viewBox="0 0 100 100"
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  <path className="yq-att-trail" d={layout.trailPath} pathLength={100} />
                  {layout.progressPath && (
                    <path
                      className="yq-att-trail-progress"
                      d={layout.progressPath}
                      pathLength={100}
                    />
                  )}
                </svg>

                <div
                  className={`yq-att-chest${complete ? " is-complete" : ""}`}
                  style={{ left: `${layout.chest.x}%`, top: `${layout.chest.y}%` }}
                  aria-hidden="true"
                >
                  <span className="yq-att-chest-glow" />
                  <img
                    src="/quest-media/themes/rewards/treasure-chest.png"
                    alt=""
                    aria-hidden="true"
                  />
                  {complete && <Sparkles className="yq-att-chest-spark" size={14} />}
                  <span className="yq-att-chest-label">
                    {complete ? "Week complete!" : "Milestone"}
                  </span>
                </div>

                {sessions.map((session, index) => {
                  const point = layout.stops[index];
                  const isSelected = selectedSession?.key === session.key;
                  const isCurrent = index === currentGlobalIndex;
                  // Labels sit on the outer side of the route so the trail and
                  // avatar pin never cross them.
                  const labelLeft = point.x <= 50;
                  const label = `${weekdayLong(session.date)} ${shortDate(session.date)}: ${stateLabel(session.state, session.isToday)}`;
                  const chip = session.isWeekStart && !isCurrent
                    ? weekChipLabel(session.weekOffset)
                    : "";
                  return (
                    <button
                      key={session.key}
                      type="button"
                      className={[
                        "yq-att-stop",
                        `is-${session.state}`,
                        isSelected ? "is-selected" : "",
                        isCurrent ? "is-current" : "",
                        labelLeft ? "label-left" : "label-right",
                      ].filter(Boolean).join(" ")}
                      style={{ left: `${point.x}%`, top: `${point.y}%` }}
                      onClick={() => setSelectedKey(session.key)}
                      aria-label={label}
                      aria-pressed={isSelected}
                    >
                      {isCurrent && (
                        <>
                          <span className="yq-att-pin" aria-hidden="true">
                            <img
                              src={avatarSrc}
                              alt=""
                              onError={() => setAvatarFailed(true)}
                            />
                          </span>
                          <span className="yq-att-current-pill" aria-hidden="true">
                            CURRENT STOP
                          </span>
                        </>
                      )}
                      {chip && (
                        <span
                          className={`yq-att-week-chip ${labelLeft ? "chip-right" : "chip-left"}`}
                          aria-hidden="true"
                        >
                          {chip}
                        </span>
                      )}
                      <span className="yq-att-stop-node">
                        {isCurrent ? (
                          <span className="yq-att-node-core" aria-hidden="true" />
                        ) : session.state === "attended" ? (
                          <Check size={19} strokeWidth={3} />
                        ) : session.state === "missed" ? (
                          <X size={16} strokeWidth={3} />
                        ) : (
                          <Star size={15} fill="currentColor" strokeWidth={1.5} />
                        )}
                      </span>
                      <span className="yq-att-stop-label">
                        <strong>{weekdayLong(session.date)}</strong>
                        <small>
                          {shortDate(session.date)}
                          {session.isToday ? " · Today" : ""}
                        </small>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {selectedSession && (
          <div className="yq-att-info-line" role="status" aria-live="polite">
            <span className="yq-att-info-detail">
              <span className={`yq-att-detail-icon is-${selectedSession.state}`} aria-hidden="true">
                {selectedSession.state === "attended"
                  ? <Check size={14} strokeWidth={3} />
                  : selectedSession.state === "missed"
                    ? <X size={13} strokeWidth={3} />
                    : <CalendarDays size={14} />}
              </span>
              <span className="yq-att-detail-line">
                <strong>
                  {weekdayShort(selectedSession.date)} · {shortDate(selectedSession.date)}
                  {selectedSession.isToday ? " · Today" : ""}
                </strong>
                <span className={`yq-att-detail-status is-${selectedSession.state}`}>
                  {stateLabel(selectedSession.state, selectedSession.isToday)}
                </span>
                {selectedSession.state !== "missed" && xpPerVisit > 0 && (
                  <span className="yq-att-detail-xp">+{xpPerVisit} XP</span>
                )}
              </span>
            </span>
            <span className="yq-att-info-stats">
              <span className="yq-att-info-stat" title="Weekly streak">
                <Flame size={14} />
                <span className="yq-att-info-label">STREAK</span>
                <strong>{weekStreak} {weekStreak === 1 ? "WEEK" : "WEEKS"}</strong>
              </span>
              <span className="yq-att-info-stat is-multiplier" title="Attendance multiplier">
                <Zap size={14} />
                <span className="yq-att-info-label">MULTIPLIER</span>
                <strong>{multiplier(currentMultiplier)}</strong>
              </span>
            </span>
          </div>
        )}
      </section>

      <div className="yq-att-legend" aria-label="Route legend">
        <span><i className="is-attended"><Check size={9} strokeWidth={3} /></i> Attended</span>
        <span><i className="is-missed" /> Missed</span>
        <span><i className="is-upcoming"><Star size={8} fill="currentColor" /></i> Scheduled</span>
        <span><i className="is-today" /> Current</span>
      </div>

      {assignedRewards.length > 0 && (
        <section className="yq-att-rewards" aria-label="Your assigned rewards">
          <div className="yq-att-rewards-heading">
            <div><Gift size={16} /><strong>Rewards you can earn</strong></div>
            <span>{assignedRewards.length} assigned</span>
          </div>
          <div className="yq-att-reward-list">
            {assignedRewards.map(reward => (
              <article className="yq-att-reward-card" key={reward.id}>
                <img
                  src="/quest-media/themes/rewards/treasure-chest.png"
                  alt=""
                  aria-hidden="true"
                />
                <div>
                  <strong>{reward.name}</strong>
                  {reward.description && <span>{reward.description}</span>}
                  {(reward.awardCount ?? 0) > 0 && (
                    <small>
                      {reward.awardCount} reward{reward.awardCount === 1 ? "" : "s"} available
                    </small>
                  )}
                </div>
              </article>
            ))}
          </div>
        </section>
      )}
    </article>
  );
}
