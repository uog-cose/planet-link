import { useState, type CSSProperties } from "react";
import { avatarAsset } from "./QuestArt";

export function MilestoneAvatar({
  avatar = "alex",
  imageUrl,
  tier = "grey",
  color,
  size = "md",
  level = 1,
  milestoneCount,
  showLevel = true,
}: {
  avatar?: string;
  imageUrl?: string | null;
  tier?: string;
  color?: string;
  size?: "sm" | "md" | "lg";
  level?: number;
  milestoneCount?: number;
  showLevel?: boolean;
}) {
  const name = avatar;
  const px = size === "sm" ? 44 : size === "lg" ? 82 : 64;
  const safeLevel = Math.max(1, Number(level) || 1);
  const hasMilestoneCount = typeof milestoneCount === "number";
  const safeMilestoneCount = hasMilestoneCount
    ? Math.max(0, Math.round(Number(milestoneCount) || 0))
    : 0;
  const badgeValue = hasMilestoneCount ? safeMilestoneCount : safeLevel;
  const badgeLabel = hasMilestoneCount
    ? `${safeMilestoneCount} milestone${safeMilestoneCount === 1 ? "" : "s"} completed`
    : `Level ${safeLevel}`;
  const showBadge = hasMilestoneCount || showLevel;
  const [failed, setFailed] = useState(false);
  return (
    <div
      className={`milestone-avatar size-${size}`}
      title={showBadge ? badgeLabel : undefined}
    >
      <div
        className={`avatar-ring tier-${tier || "grey"}`}
        style={{ "--avatar-ring": color || "var(--accent)" } as CSSProperties}
      >
        <div className="avatar-shell">
          {failed ? (
            <img
              className="avatar-image"
              src="/quest-media/graphics/broken-image.svg"
              alt=""
              width={px}
              height={px}
            />
          ) : (
            <img
              className="avatar-image"
              src={imageUrl || avatarAsset(name)}
              alt=""
              width={px}
              height={px}
              loading="eager"
              onError={() => setFailed(true)}
            />
          )}
        </div>
        {showBadge && (
          <span className="avatar-level" aria-label={badgeLabel}>
            {badgeValue}
          </span>
        )}
      </div>
    </div>
  );
}
