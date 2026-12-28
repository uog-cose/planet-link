import { Crown } from "lucide-react";
import { t } from "../../../i18n";
import { AnimatedNumber } from "./AnimatedNumber";
import { initials, num } from "./format";
import { Segments } from "./Segments";
import type { PublicGroup } from "./types";

const MAX_LANES = 10;
const keyOf = (g: PublicGroup) => String(g.id ?? g.name);

export function GroupRace({
  rows,
  colours,
  periodLabel,
  periodIndex,
  periodCount,
  periodMs,
  minimumGroupSize,
}: {
  rows: PublicGroup[];
  colours: Map<string, string>;
  periodLabel: string;
  periodIndex: number;
  periodCount: number;
  periodMs: number;
  minimumGroupSize: number;
}) {
  const shown = rows.slice(0, MAX_LANES);
  const hidden = rows.length - shown.length;
  const n = Math.max(1, shown.length);
  const best = Math.max(
    0,
    ...shown.filter((g) => g.ranked).map((g) => Number(g.averageXpPerMember || 0)),
  );
  // Lanes keep a stable DOM order (so CSS can slide them to a new position)
  // and take their place from --i, which follows the current ranking.
  const stable = shown
    .map((g, i) => ({ g, i }))
    .sort((a, b) => keyOf(a.g).localeCompare(keyOf(b.g), undefined, { numeric: true }));

  return (
    <section className="pb-race" aria-labelledby="pb-race-title">
      <header className="pb-panel-head">
        <div>
          <h2 id="pb-race-title">{t("boardGroupRace")}</h2>
          <p className="pb-note">{t("boardGroupRaceNote")}</p>
        </div>
        <div className="pb-period">
          <span className="pb-period-name" key={periodLabel}>
            {periodLabel}
          </span>
          <Segments count={periodCount} index={periodIndex} ms={periodMs} />
        </div>
      </header>
      {shown.length === 0 ? (
        <p className="pb-empty-note">{t("boardNoGroups")}</p>
      ) : (
        <ol
          className="pb-lanes"
          style={{ ["--n" as string]: n }}
          data-dense={n > 6}
        >
          {stable.map(({ g, i }) => {
            const avg = Number(g.averageXpPerMember || 0);
            const ranked = Boolean(g.ranked);
            const width = ranked && best > 0 ? Math.max(3, (avg / best) * 100) : 0;
            return (
              <li
                key={keyOf(g)}
                className="pb-lane"
                data-ranked={ranked}
                data-first={ranked && g.rank === 1}
                style={{
                  ["--i" as string]: i,
                  ["--c" as string]: colours.get(keyOf(g)) || "#5FD3A0",
                  ["--w" as string]: `${width}%`,
                }}
              >
                <span className="pb-rank">
                  {ranked && g.rank === 1 ? (
                    <Crown aria-hidden="true" />
                  ) : ranked ? (
                    g.rank
                  ) : (
                    "–"
                  )}
                </span>
                <span className="pb-who">
                  <b>{g.name}</b>
                  <small>
                    {ranked
                      ? `${t("boardMembers", { count: num(g.eligibleMembers) })}, ${t("boardTotalXp", { xp: num(g.xp) })}`
                      : t("boardNeedsMembers", { count: minimumGroupSize })}
                  </small>
                </span>
                <span className="pb-track">
                  <i className="pb-fill">
                    <span className="pb-token" aria-hidden="true">
                      {initials(g.name)}
                    </span>
                  </i>
                </span>
                <span className="pb-val">
                  {ranked ? <AnimatedNumber value={avg} digits={1} duration={900} /> : "–"}
                  <small>{t("boardPerMember")}</small>
                </span>
              </li>
            );
          })}
        </ol>
      )}
      {hidden > 0 && (
        <p className="pb-more">{t("boardMoreGroups", { count: hidden })}</p>
      )}
    </section>
  );
}
