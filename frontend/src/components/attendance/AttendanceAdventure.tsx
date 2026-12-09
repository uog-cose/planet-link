import { useMemo, useState } from "react";
import { CalendarDays, Check, ChevronDown, ChevronUp, Clock3, Flame, History, Sparkles } from "lucide-react";
import "./AttendanceAdventure.css";

type AttendanceRecord = {
  attendance_date?: string;
  attended_at?: string;
};

type AttendanceAdventureProps = {
  assignedDays?: unknown;
  last7?: unknown;
  attendanceHistory?: AttendanceRecord[];
  currentStreak?: number;
  currentMultiplier?: number;
  todayAttended?: boolean;
};

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAY_POSITIONS = [
  { left: 68, top: 75 },
  { left: 43, top: 65 },
  { left: 70, top: 55 },
  { left: 43, top: 44 },
  { left: 68, top: 34 },
  { left: 43, top: 25 },
  { left: 68, top: 16 },
];

function localDateKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function parseDateKey(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return null;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return Number.isNaN(date.getTime()) || localDateKey(date) !== `${match[1]}-${match[2]}-${match[3]}`
    ? null
    : `${match[1]}-${match[2]}-${match[3]}`;
}

function formatHistoryDate(value: string) {
  const parsed = parseDateKey(value);
  if (!parsed) return "Date unavailable";
  const [year, month, day] = parsed.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, {
    weekday: "long",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(year, month - 1, day, 12));
}

export function AttendanceAdventure({
  assignedDays,
  last7,
  attendanceHistory = [],
  currentStreak = 0,
  currentMultiplier = 1,
  todayAttended = false,
}: AttendanceAdventureProps) {
  const [showHistory, setShowHistory] = useState(false);
  const today = new Date();
  const todayKey = localDateKey(today);
  const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));

  const schedule = useMemo(() => {
    if (!Array.isArray(assignedDays)) return new Set<number>();
    return new Set(
      assignedDays
        .map(Number)
        .filter((day) => Number.isInteger(day) && day >= 0 && day <= 6),
    );
  }, [assignedDays]);

  const attendedFlags = Array.isArray(last7) ? last7 : [];
  const days = WEEKDAYS.map((label, index) => {
    const date = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + index);
    const dateKey = localDateKey(date);
    const isScheduled = schedule.has(index);
    const attended = Boolean(attendedFlags[index]) || (index === (today.getDay() + 6) % 7 && todayAttended);
    const isToday = dateKey === todayKey;
    const missed = isScheduled && dateKey < todayKey && !attended;
    const state = !isScheduled
      ? "rest"
      : attended
        ? "attended"
        : missed
          ? "missed"
          : isToday
            ? "today"
            : "upcoming";
    return { label, index, dateKey, date, isScheduled, attended, isToday, missed, state };
  });

  const latestAttended = days.reduce((latest, day) => day.attended ? day.index : latest, -1);
  const frogPosition = latestAttended >= 0
    ? DAY_POSITIONS[latestAttended]
    : { left: 14, top: 82 };
  const scheduledDays = days.filter((day) => day.isScheduled);
  const attendedCount = scheduledDays.filter((day) => day.attended).length;
  const weekComplete = scheduledDays.length > 0 &&
    scheduledDays.every((day) => day.dateKey <= todayKey && day.attended);

  const history = useMemo(() => {
    const byDate = new Map<string, AttendanceRecord>();
    attendanceHistory.forEach((record) => {
      const key = parseDateKey(record.attendance_date) ||
        (record.attended_at ? parseDateKey(record.attended_at.slice(0, 10)) : null);
      if (key) byDate.set(key, record);
    });
    return Array.from(byDate.keys())
      .sort((a, b) => b.localeCompare(a))
      .slice(0, 10);
  }, [attendanceHistory]);

  const weekLabel = `${new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(monday)} – ${new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6))}`;

  return (
    <article className="yq-kid-panel yq-attendance-adventure" aria-labelledby="attendance-adventure-title">
      <div className="yq-attendance-adventure-heading">
        <div>
          <span className="yq-kid-eyebrow">SHOWING UP IS A WIN</span>
          <h2 id="attendance-adventure-title">My attendance adventure</h2>
          <p>{weekLabel} · Keep hopping through the week!</p>
        </div>
        <button
          className="yq-attendance-history-toggle"
          type="button"
          onClick={() => setShowHistory((value) => !value)}
          aria-expanded={showHistory}
          aria-controls="yq-attendance-history"
        >
          <History size={16} />
          {showHistory ? "This week" : "History"}
          {showHistory ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
      </div>

      <div className="yq-attendance-scene" role="group" aria-label="Your attendance journey for this week">
        <img
          className="yq-attendance-scene-art"
          src="/quest-media/graphics/attendance-pond-background.webp"
          alt=""
          aria-hidden="true"
        />
        <div className="yq-attendance-scene-title" aria-hidden="true">
          <strong>My Attendance Adventure</strong>
          <span>{weekComplete ? "You reached the treasure!" : "Keep hopping through the week!"}</span>
        </div>
        <div className="yq-attendance-days" role="list" aria-label="Monday to Sunday attendance days">
          {days.map((day) => (
            <div
              key={day.dateKey}
              className={`yq-attendance-day is-${day.state}${day.isToday ? " is-current-day" : ""}`}
              style={{ left: `${DAY_POSITIONS[day.index].left}%`, top: `${DAY_POSITIONS[day.index].top}%` }}
              aria-label={`${day.label} ${day.dateKey}: ${
                day.state === "attended" ? "attended" :
                day.state === "missed" ? "missed scheduled attendance" :
                day.state === "rest" ? "not scheduled" :
                day.state === "today" ? "scheduled today" : "upcoming scheduled day"
              }`}
            >
              <span className="yq-attendance-day-label">{day.label}</span>
              <span className="yq-attendance-day-mark" aria-hidden="true">
                {day.state === "attended" ? <Check size={17} strokeWidth={4} /> :
                  day.state === "missed" ? "!" :
                  day.state === "rest" ? "🌼" :
                  day.state === "today" ? "⭐" : "✦"}
              </span>
              {day.isToday && <span className="yq-attendance-today-tag">TODAY</span>}
            </div>
          ))}
        </div>
        <div
          className={`yq-attendance-frog${latestAttended >= 0 ? " is-hopping" : ""}`}
          style={{ left: `${frogPosition.left}%`, top: `${frogPosition.top}%` }}
          aria-label={latestAttended >= 0 ? `Frog reached ${WEEKDAYS[latestAttended]}` : "Frog is ready to start"}
          role="img"
        >
          🐸
        </div>
        <div className={`yq-attendance-treasure${weekComplete ? " is-unlocked" : ""}`} aria-hidden="true">
          {weekComplete ? "✨" : "🔒"}
        </div>
        <div className="yq-attendance-scene-stats" aria-label={`${attendedCount} of ${scheduledDays.length} scheduled days attended`}>
          <div><span>🐸</span><small>Attended</small><strong>{attendedCount}</strong></div>
          <div><span>⭐</span><small>Scheduled</small><strong>{scheduledDays.length}</strong></div>
          <div><span>🔥</span><small>Streak</small><strong>{Math.max(0, Number(currentStreak) || 0)}</strong></div>
        </div>
      </div>

      <div className="yq-attendance-legend" aria-label="Attendance key">
        <span><i className="is-attended"><Check size={11} /></i> Attended</span>
        <span><i className="is-missed">·</i> Missed</span>
        <span><i className="is-upcoming">⭐</i> Scheduled</span>
        <span><i className="is-rest">🌼</i> Day off</span>
      </div>

      <div className="yq-attendance-message" role="status" aria-live="polite">
        {weekComplete ? (
          <><Sparkles size={17} /> Amazing! You completed all your scheduled days this week!</>
        ) : days.some((day) => day.isToday && day.attended) ? (
          <><Check size={17} /> Today's visit is counted. Great hopping!</>
        ) : days.some((day) => day.isToday && day.isScheduled) ? (
          <><Clock3 size={17} /> Today is one of your attendance days. Your check-in will light up this lily pad.</>
        ) : (
          <><Flame size={17} /> Your next scheduled day is waiting. Keep your adventure going!</>
        )}
      </div>

      {currentMultiplier > 1 && (
        <p className="yq-attendance-multiplier"><Flame size={15} /> Your attendance streak earns a {currentMultiplier}× XP boost.</p>
      )}

      {showHistory && (
        <section className="yq-attendance-history" id="yq-attendance-history" aria-label="Recent attendance history">
          <h3><CalendarDays size={18} /> Recent attendance</h3>
          {history.length ? (
            <ul>
              {history.map((date) => (
                <li key={date}>
                  <span className="yq-attendance-history-check"><Check size={15} /></span>
                  <span>{formatHistoryDate(date)}</span>
                  <strong>Attended</strong>
                </li>
              ))}
            </ul>
          ) : (
            <p>No attendance check-ins have been recorded yet.</p>
          )}
          <small>Showing the most recent attendance records available on your dashboard.</small>
        </section>
      )}
    </article>
  );
}
