import { Pill } from "./ui";

export type GameAttemptRow = {
  attemptId?: string;
  score?: number;
  scoreUnit?: string;
  performance?: number;
  attemptXp?: number;
  awardedXp?: number;
  isBest?: boolean;
  isSelected?: boolean;
};

export function GameAttemptBreakdown({
  attempts,
  percent = false,
}: {
  attempts?: GameAttemptRow[];
  percent?: boolean;
}) {
  if (!attempts?.length) return null;
  return (
    <div className="game-attempts">
      <span className="eyebrow">ATTEMPTS</span>
      {attempts.map((attempt, index) => (
        <div
          className="game-attempt-row"
          key={attempt.attemptId || `${index}-${attempt.score}`}
        >
          <span>
            Attempt {index + 1}: {Number(attempt.score ?? 0)}
            {percent ? "% match" : ` ${attempt.scoreUnit || ""}`.trimEnd()}
          </span>
          <b>{Number(attempt.attemptXp ?? 0)} XP</b>
          {attempt.isSelected ? (
            <Pill>{attempt.isBest ? "Best · selected" : "Selected"}</Pill>
          ) : attempt.isBest ? (
            <Pill>Best</Pill>
          ) : null}
        </div>
      ))}
    </div>
  );
}
