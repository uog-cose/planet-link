import { t } from "../../../i18n";
import { EventMap } from "../../../components/EventMap";
import { AnimatedNumber } from "./AnimatedNumber";
import { eventWhen, num } from "./format";
import type { PublicData, PublicEvent } from "./types";

const MAX_DOTS = 60;

export function RisersScene({ data }: { data: PublicData }) {
  const rows = (data.highRisers || []).slice(0, 5);
  const best = Math.max(1, ...rows.map((r) => Number(r.xp || 0)));
  const earned = rows.some((r) => Number(r.xp || 0) > 0);
  return (
    <>
      <header className="pb-scene-head">
        <h2>{t("boardRisersTitle")}</h2>
        <p className="pb-note">{t("boardRisersNote")}</p>
      </header>
      {!earned ? (
        <p className="pb-empty-note">{t("boardRisersEmpty")}</p>
      ) : (
        <ol className="pb-risers">
          {rows.map((r, i) => (
            <li
              key={`${r.name}-${i}`}
              data-first={i === 0}
              style={{
                ["--w" as string]: `${Math.max(4, (Number(r.xp || 0) / best) * 100)}%`,
                ["--d" as string]: `${i * 90}ms`,
              }}
            >
              <span className="pb-rank">{i + 1}</span>
              <b className="pb-rname">{r.name}</b>
              <span className="pb-rbar">
                <i />
              </span>
              <span className="pb-rxp">
                +<AnimatedNumber value={Number(r.xp || 0)} duration={900} />
                <small>{t("boardXp")}</small>
              </span>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

export function ChallengesScene({ data }: { data: PublicData }) {
  const p = data.challengeProgress || {};
  const total = Number(p.total || 0);
  const completed = Number(p.completed || 0);
  const live = Number(p.active || 0);
  const explore = Math.max(0, total - completed - live);
  const parts = [
    { key: "done", label: t("boardChallengesCompleted"), value: completed },
    { key: "live", label: t("boardChallengesLive"), value: live },
    { key: "todo", label: t("boardChallengesToExplore"), value: explore },
  ];
  return (
    <>
      <header className="pb-scene-head">
        <h2>{t("boardChallengesTitle")}</h2>
        <p className="pb-note">{t("boardChallengesNote")}</p>
      </header>
      <div className="pb-stack" aria-hidden="true">
        {parts.map((x) => (
          <i
            key={x.key}
            data-part={x.key}
            style={{ flexGrow: x.value, flexBasis: 0 }}
            hidden={x.value <= 0}
          />
        ))}
      </div>
      <dl className="pb-parts">
        {parts.map((x) => (
          <div key={x.key} data-part={x.key}>
            <dt>{x.label}</dt>
            <dd>
              <AnimatedNumber value={x.value} duration={900} />
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

export function CheckInScene({ data }: { data: PublicData }) {
  const stats = data.stats || {};
  const here = Number(stats.attendanceToday || 0);
  const registered = Math.max(
    here,
    Number(stats.attendanceRegistered || stats.participants || 0),
  );
  const per = Math.max(1, Math.ceil(registered / MAX_DOTS));
  const dots = Math.max(1, Math.ceil(registered / per));
  const lit = Math.min(dots, Math.round(here / per));
  return (
    <>
      <header className="pb-scene-head">
        <h2>{t("boardCheckInTitle")}</h2>
        <p className="pb-note">
          {t("boardCheckInNote", { here: num(here), registered: num(registered) })}
        </p>
      </header>
      <p className="pb-bignum">
        <AnimatedNumber value={here} duration={1100} />
      </p>
      <ul className="pb-crowd" aria-hidden="true">
        {Array.from({ length: dots }, (_, i) => (
          <li
            key={i}
            data-lit={i < lit}
            style={{ ["--d" as string]: `${Math.min(i, lit) * 18}ms` }}
          />
        ))}
      </ul>
      {per > 1 && (
        <p className="pb-fine">{t("boardCheckInDots", { count: per })}</p>
      )}
    </>
  );
}

export function EventScene({
  event,
  events,
}: {
  event: PublicEvent;
  events: PublicEvent[];
}) {
  const label =
    event.status === "current"
      ? t("boardEventNow")
      : event.status === "ended"
        ? t("boardEventLast")
        : t("boardEventNext");
  const hasPoint =
    Number.isFinite(Number(event.lat)) && Number.isFinite(Number(event.lng));
  return (
    <div className="pb-event">
      <header className="pb-scene-head">
        <p className="pb-chip" data-status={event.status}>
          {label}
        </p>
        <h2>{event.title}</h2>
        <p className="pb-lead">{eventWhen(event.startAt)}</p>
        {event.locationName && <p className="pb-lead">{event.locationName}</p>}
      </header>
      {hasPoint && (
        <div className="pb-map">
          <EventMap
            value={event as any}
            events={events as any}
            expandable={false}
            locate={false}
          />
        </div>
      )}
    </div>
  );
}
