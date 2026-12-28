import { useEffect, useRef, useState } from "react";
import { t } from "../../../i18n";
import { AnimatedNumber } from "./AnimatedNumber";
import { compact, num } from "./format";
import { useTween } from "./hooks";

/* The trail is drawn in a 1000 x 132 box and scaled with its container.
   Labels and the marker are HTML laid over it so text never gets stretched. */
const W = 1000;
const H = 132;
const X0 = 28;
const X1 = 972;
const yAt = (x: number) =>
  72 - 26 * Math.sin(((x - X0) / (X1 - X0)) * Math.PI * 3 + 0.5);

function route(toX: number) {
  const steps = Math.max(2, Math.ceil(((toX - X0) / (X1 - X0)) * 120));
  let d = "";
  for (let i = 0; i <= steps; i += 1) {
    const x = X0 + ((toX - X0) * i) / steps;
    d += `${i ? "L" : "M"}${x.toFixed(1)} ${yAt(x).toFixed(1)} `;
  }
  return d;
}

const FULL_ROUTE = route(X1);
const MILESTONES = [0.25, 0.5, 0.75, 1];

export function Trail({ xp, target }: { xp: number; target?: number }) {
  const shownXp = useTween(xp, 1800);
  const goal = target && target > 0 ? target : 0;
  const progress = goal ? Math.min(1, shownXp / goal) : 0;
  const reached = goal > 0 && xp >= goal;

  // Celebrate new XP arriving while the board is on screen.
  const seen = useRef<number | undefined>(undefined);
  const [gain, setGain] = useState(0);
  useEffect(() => {
    const before = seen.current;
    seen.current = xp;
    if (before === undefined || xp <= before) return;
    setGain(xp - before);
    const id = window.setTimeout(() => setGain(0), 7000);
    return () => window.clearTimeout(id);
  }, [xp]);

  const markerX = X0 + progress * (X1 - X0);
  const markerY = yAt(markerX);
  const pct = Math.round(progress * 100);

  return (
    <section className="pb-hero" data-trail={goal ? "on" : "off"}>
      <div className="pb-hero-copy">
        <p className="pb-hero-lead">{t("boardEarnedTogether")}</p>
        <p
          className="pb-hero-num"
          aria-label={`${num(xp)} XP`}
          style={{ ["--len" as string]: num(xp).length }}
        >
          <span>
            <AnimatedNumber value={xp} duration={1800} />
          </span>
          <small>{t("boardXp")}</small>
          {gain > 0 && (
            <b className="pb-gain" key={xp}>
              +{num(gain)}
            </b>
          )}
        </p>
        {goal > 0 && (
          <p className="pb-hero-sub">
            {reached
              ? t("boardGoalReached")
              : t("boardGoalToGo", {
                  remaining: num(Math.max(0, goal - xp)),
                  target: num(goal),
                })}
          </p>
        )}
      </div>
      {goal > 0 && (
        <div className="pb-trail" aria-hidden="true">
          <svg viewBox={`0 0 ${W} ${H}`} focusable="false">
            <path className="pb-trail-road" d={FULL_ROUTE} />
            {progress > 0 && (
              <path className="pb-trail-walked" d={route(markerX)} />
            )}
          </svg>
          {MILESTONES.map((q) => {
            const x = X0 + q * (X1 - X0);
            return (
              <span
                key={q}
                className={`pb-flag${q === 1 ? " is-goal" : ""}`}
                data-hit={progress >= q - 0.0005}
                style={{
                  left: `${(x / W) * 100}%`,
                  top: `${(yAt(x) / H) * 100}%`,
                }}
              >
                <svg viewBox="0 0 20 30" focusable="false">
                  <path d="M3 29V2" />
                  <path d="M3 3h15l-4.5 5.2L18 13.5H3z" />
                </svg>
                <em>
                  {q === 1
                    ? `${compact(goal)} ${t("boardGoalFlag")}`
                    : compact(goal * q)}
                </em>
              </span>
            );
          })}
          <span
            className="pb-marker"
            style={{
              left: `${(markerX / W) * 100}%`,
              top: `${(markerY / H) * 100}%`,
            }}
          >
            <i />
            <b>{pct}%</b>
          </span>
        </div>
      )}
    </section>
  );
}
