import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import "./board/board.css";
import { Expand, Minimize } from "lucide-react";
import { api } from "../../api";
import { t } from "../../i18n";
import { useLiveDashboard } from "../../hooks/useLiveDashboard";
import { Trail } from "./board/Trail";
import { GroupRace } from "./board/GroupRace";
import { Segments } from "./board/Segments";
import { InstanceFilter } from "./board/InstanceFilter";
import {
  CheckInScene,
  ChallengesScene,
  EventScene,
  RisersScene,
} from "./board/Scenes";
import { AnimatedNumber } from "./board/AnimatedNumber";
import { boardPalette, GROUP_COLOURS } from "./board/palette";
import { useIdlePointer, useNow, useRotation } from "./board/hooks";
import type {
  PeriodKey,
  PublicData,
  PublicGroup,
  SceneKey,
} from "./board/types";

const PERIODS: PeriodKey[] = ["weekly", "monthly", "overall"];
const PERIOD_MS = 10000;
const SCENE_MS = 12000;
const HEARTBEAT_MS = 90000;
const RETRY_MS = 15000;
const STORE_KEY = "yq-public-instance";

const readStored = () => {
  try {
    return window.localStorage.getItem(STORE_KEY) || "";
  } catch {
    return "";
  }
};
const writeStored = (id: string) => {
  try {
    if (id) window.localStorage.setItem(STORE_KEY, id);
    else window.localStorage.removeItem(STORE_KEY);
  } catch {
    /* A TV browser may block storage; the board still works without it. */
  }
};

function initialAccess() {
  const match = window.location.pathname.match(
    /^\/public\/map\/(\d+)\/([A-Za-z0-9]{6,16})$/,
  );
  const params = new URLSearchParams(window.location.search);
  if (match) return { instanceId: match[1], mapAccess: match[2].toUpperCase() };
  return {
    instanceId: params.get("instanceId") || readStored(),
    mapAccess: params.get("mapAccess") || "",
  };
}

const periodLabel = (key: PeriodKey) =>
  key === "weekly"
    ? t("boardPeriodWeekly")
    : key === "monthly"
      ? t("boardPeriodMonthly")
      : t("boardPeriodOverall");

export function Public() {
  const initial = useMemo(initialAccess, []);
  const [instanceId, setInstanceId] = useState(initial.instanceId);
  const mapAccess = initial.mapAccess;
  const [data, setData] = useState<PublicData>();
  const [failures, setFailures] = useState(0);
  const sequence = useRef(0);

  const load = useCallback(() => {
    // Newer requests win; older answers are simply ignored (not aborted, so
    // the shared API helper never reports a half-read response as an error).
    const mine = ++sequence.current;
    const q = new URLSearchParams();
    if (instanceId) q.set("instanceId", instanceId);
    if (mapAccess) q.set("mapAccess", mapAccess);
    q.set("_", String(Date.now()));
    api<PublicData>(`/public/?${q.toString()}`, {
      cache: "no-store",
    })
      .then((next) => {
        if (mine !== sequence.current) return;
        setData(next);
        setFailures(0);
      })
      .catch((e: unknown) => {
        if (mine !== sequence.current) return;
        // A programme that was withdrawn since this screen last chose it:
        // fall back to the default one rather than showing an error forever.
        if ((e as { status?: number })?.status === 404 && instanceId) {
          writeStored("");
          setInstanceId("");
          return;
        }
        setFailures((n) => n + 1);
      });
  }, [instanceId, mapAccess]);

  useEffect(() => {
    load();
    return () => {
      sequence.current += 1; // ignore anything still in flight after unmount
    };
  }, [load]);

  // Unattended screens: retry after a failure, and refresh now and then in
  // case the live connection has quietly dropped.
  useEffect(() => {
    if (!failures) return;
    const id = window.setTimeout(load, RETRY_MS);
    return () => window.clearTimeout(id);
  }, [failures, load]);
  useEffect(() => {
    const id = window.setInterval(() => {
      if (document.visibilityState !== "hidden") load();
    }, HEARTBEAT_MS);
    return () => window.clearInterval(id);
  }, [load]);
  useLiveDashboard(
    "public",
    load,
    instanceId || (data?.instanceId ? String(data.instanceId) : ""),
    Boolean(data),
  );

  const select = (next: string) => {
    if (!next || next === String(data?.instanceId)) return;
    setInstanceId(next);
    writeStored(next);
    const url = new URL(window.location.href);
    url.searchParams.set("instanceId", next);
    window.history.replaceState(null, "", url.pathname + url.search);
  };

  if (!data)
    return (
      <main className="pb pb-boot" style={boardPalette()}>
        <div className="pb-bg" aria-hidden="true" />
        <img src="/youth-quest-icon-192.png" alt="" />
        {failures ? (
          <div role="alert">
            <h1>{t("boardUnavailableTitle")}</h1>
            <p>{t("boardUnavailableBody")}</p>
          </div>
        ) : (
          <div role="status" aria-label={t("boardLoading")}>
            <span className="pb-pulse" />
          </div>
        )}
      </main>
    );

  return (
    <Board
      data={data}
      mapAccess={mapAccess}
      requestedId={instanceId}
      stale={failures > 0}
      onSelect={select}
    />
  );
}

function Board({
  data,
  mapAccess,
  requestedId,
  stale,
  onSelect,
}: {
  data: PublicData;
  mapAccess: string;
  requestedId: string;
  stale: boolean;
  onSelect: (id: string) => void;
}) {
  const v = data.visibility || {};
  const stats = data.stats || {};
  const [fullscreen, setFullscreen] = useState(
    () => Boolean(document.fullscreenElement),
  );
  const now = useNow();
  const idle = useIdlePointer();
  const palette = useMemo(() => boardPalette(data.themeConfig), [data.themeConfig]);
  useEffect(() => {
    const sync = () => setFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  const toggleFullscreen = async () => {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen?.();
      } else {
        await document.exitFullscreen?.();
      }
    } catch {
      /* Browsers may reject full screen outside a direct user gesture. */
    }
  };

  /* Group race: the period shown rotates, and every group keeps one colour. */
  const overall = data.groupMetrics || data.groups || [];
  const boards = data.groupLeaderboards || {};
  const periods = PERIODS.filter((p) => boards[p]?.length);
  const keys: PeriodKey[] = periods.length ? periods : overall.length ? ["overall"] : [];
  const periodIndex = useRotation(keys.length, PERIOD_MS);
  const period = keys[periodIndex];
  const rows: PublicGroup[] = period
    ? periods.length
      ? boards[period] || []
      : overall
    : [];
  const colours = useMemo(() => {
    const ids = new Set<string>();
    [...overall, ...PERIODS.flatMap((p) => boards[p] || [])].forEach((g) =>
      ids.add(String(g.id ?? g.name)),
    );
    const sorted = [...ids].sort((a, b) =>
      a.localeCompare(b, undefined, { numeric: true }),
    );
    return new Map(
      sorted.map((id, i) => [id, GROUP_COLOURS[i % GROUP_COLOURS.length]]),
    );
  }, [overall, boards]);
  const showRace = v.groups !== false && Array.isArray(data.groups ?? data.groupMetrics);

  /* Spotlight: scenes that have data to show, one after another. */
  const event =
    mapAccess && data.mapAccessGranted && v.event !== false
      ? data.currentEvent || data.nextEvent || data.lastEvent
      : null;
  const scenes: SceneKey[] = [];
  // The private map link opens straight onto the event map; the other scenes
  // still follow in the spotlight rotation.
  if (event) scenes.push("event");
  if (v.highRisers !== false && Array.isArray(data.highRisers)) scenes.push("risers");
  if (v.challengeProgress !== false && data.challengeProgress) scenes.push("challenges");
  if (v.attendance !== false && stats.attendanceToday !== undefined) scenes.push("checkin");
  const sceneIndex = useRotation(scenes.length, SCENE_MS);

  const facts = [
    v.participants !== false && stats.participants !== undefined
      ? { label: t("boardFactParticipants"), value: Number(stats.participants) }
      : null,
    v.skillsCompleted !== false && stats.skillsCompleted !== undefined
      ? { label: t("boardFactSkills"), value: Number(stats.skillsCompleted) }
      : null,
    v.challengesCompleted !== false && stats.challengesCompleted !== undefined
      ? { label: t("boardFactChallenges"), value: Number(stats.challengesCompleted) }
      : null,
    v.attendance !== false && stats.attendanceToday !== undefined
      ? { label: t("boardFactCheckedIn"), value: Number(stats.attendanceToday) }
      : null,
  ].filter(Boolean) as Array<{ label: string; value: number }>;

  const showHero = v.collectiveXp !== false && data.collectiveXp !== undefined;
  const columns = (showRace ? 1 : 0) + (scenes.length ? 1 : 0);
  const name = data.programme || "Youth Quest";
  const selected = String(data.instanceId ?? "");
  const switching = Boolean(requestedId) && requestedId !== selected;

  return (
    <main
      className="pb"
      style={palette}
      data-idle={idle}
      data-switching={switching}
    >
      <div className="pb-bg" aria-hidden="true" />
      <header className="pb-head">
        <div className="pb-brand">
          <img src="/youth-quest-icon-192.png" alt="" />
          <div>
            <h1>{name}</h1>
            {data.location && v.location !== false && <p>{data.location}</p>}
          </div>
        </div>
        <div className="pb-head-end">
          <p className="pb-live" data-state={stale ? "stale" : "live"}>
            <i aria-hidden="true" />
            {stale ? t("boardReconnecting") : t("boardLive")}
          </p>
          <time className="pb-clock" dateTime={now.toISOString()}>
            <span>{now.toLocaleDateString(undefined, { weekday: "short" })}</span>{" "}
            {now.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
          </time>
          <InstanceFilter
            items={data.instances || []}
            total={Number(data.instanceCount ?? data.instances?.length ?? 0)}
            value={selected}
            onChange={onSelect}
          />
        </div>
      </header>

      <div className="pb-body" key={selected}>
        {showHero && (
          <Trail
            xp={Number(data.collectiveXp || 0)}
            target={v.targetXp !== false ? Number(data.targetXp || 0) : undefined}
          />
        )}

        {columns > 0 && (
          <div className="pb-main" data-cols={columns}>
            {showRace && (
              <GroupRace
                rows={rows}
                colours={colours}
                periodLabel={period ? periodLabel(period) : ""}
                periodIndex={periodIndex}
                periodCount={keys.length}
                periodMs={PERIOD_MS}
                minimumGroupSize={Number(data.groupScoring?.minimumGroupSize || 2)}
              />
            )}
            {scenes.length > 0 && (
              <section className="pb-spot">
                <div className="pb-scenes">
                  {scenes.map((key, i) => (
                    <div
                      key={key}
                      className="pb-scene"
                      data-scene={key}
                      data-on={i === sceneIndex}
                    >
                      {key === "risers" && <RisersScene data={data} />}
                      {key === "challenges" && <ChallengesScene data={data} />}
                      {key === "checkin" && <CheckInScene data={data} />}
                      {key === "event" && event && (
                        <EventScene event={event} events={data.events || []} />
                      )}
                    </div>
                  ))}
                </div>
                <Segments count={scenes.length} index={sceneIndex} ms={SCENE_MS} />
              </section>
            )}
          </div>
        )}

        {!showHero && columns === 0 && (
          <div className="pb-nothing">
            <h2>{t("boardNothingTitle")}</h2>
            <p>{t("boardNothingBody")}</p>
          </div>
        )}

        {facts.length > 0 && (
          <dl className="pb-facts" data-count={facts.length}>
            {facts.map((f) => (
              <div key={f.label}>
                <dt>{f.label}</dt>
                <dd>
                  <AnimatedNumber value={f.value} duration={1400} />
                </dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      <button
        type="button"
        className="pb-fullscreen"
        aria-label={fullscreen ? t("exitFullscreen") : t("fullscreen")}
        title={fullscreen ? t("exitFullscreen") : t("fullscreen")}
        onClick={toggleFullscreen}
      >
        {fullscreen ? <Minimize aria-hidden="true" /> : <Expand aria-hidden="true" />}
      </button>
    </main>
  );
}
