import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, ShieldAlert, X } from "lucide-react";
import { Button } from "../../../components/ui";
import { useToast } from "../../../components/ToastProvider";
import { generateUUID } from "../../../utils/uuid";
import { cardPreview, issueCard, playersOverview } from "../actions";
import type {
  BehaviourMeta,
  CardPreview,
  PlayerOverviewItem,
} from "../types";
import { SearchableSelect } from "./SearchableSelect";
import { StatusPill } from "./StatusPill";

interface Props {
  open: boolean;
  meta: BehaviourMeta;
  initialPlayer?: { id: number; gamertag: string } | null;
  initialGroupId?: number | null;
  lockedGroup?: { id: number; name: string } | null;
  onClose: () => void;
  onIssued: () => void;
}

export function CardIssueModal({
  open,
  meta,
  initialPlayer,
  initialGroupId,
  lockedGroup,
  onClose,
  onIssued,
}: Props) {
  const { show } = useToast();
  const [players, setPlayers] = useState<PlayerOverviewItem[]>([]);
  const [loadingPlayers, setLoadingPlayers] = useState(false);
  const [playerId, setPlayerId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [level, setLevel] = useState("");
  const [description, setDescription] = useState("");
  const [preview, setPreview] = useState<CardPreview | null>(null);
  const [requestKey, setRequestKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setPlayerId(initialPlayer ? String(initialPlayer.id) : "");
    setGroupId(
      lockedGroup
        ? String(lockedGroup.id)
        : initialGroupId
          ? String(initialGroupId)
          : "",
    );
    setLevel("");
    setDescription("");
    setPreview(null);
    setRequestKey("");
    setBusy(false);
    setError("");
    setLoadingPlayers(true);
    playersOverview()
      .then((result) => setPlayers(result.items || []))
      .catch(() =>
        setError("Unable to load young people from your programme."),
      )
      .finally(() => setLoadingPlayers(false));
  }, [open, initialPlayer?.id, initialGroupId, lockedGroup?.id]);

  const selectedPlayer = useMemo(() => {
    const found = players.find((row) => String(row.id) === playerId);
    if (found) return found;
    if (initialPlayer && String(initialPlayer.id) === playerId) {
      return {
        id: initialPlayer.id,
        gamertag: initialPlayer.gamertag,
        username: "",
        yellowCount: 0,
        streak: 0,
        multiplier: 1,
        status: {
          code: "clear",
          label: "Clear",
          restricted: false,
          activeCount: 0,
        },
        restrictionLabels: [],
        groups: lockedGroup
          ? [{ id: lockedGroup.id, name: lockedGroup.name, programmeName: "" }]
          : [],
      } satisfies PlayerOverviewItem;
    }
    return null;
  }, [players, playerId, initialPlayer, lockedGroup]);

  useEffect(() => {
    if (!open) return;
    const available = lockedGroup
      ? [lockedGroup]
      : (selectedPlayer?.groups || []).map((group) => ({
          id: group.id,
          name: group.name,
          programmeName: group.programmeName,
        }));
    if (!available.length) return;
    if (!groupId || !available.some((group) => String(group.id) === groupId)) {
      setGroupId(String(available[0].id));
    }
  }, [open, players, playerId, lockedGroup?.id]);

  if (!open) return null;

  const eligiblePlayers = lockedGroup
    ? players.filter((row) =>
        row.groups.some((group) => group.id === lockedGroup.id),
      )
    : players;

  const playerOptions = eligiblePlayers.map((row) => ({
    value: String(row.id),
    label: row.gamertag,
    hint: row.groups.map((group) => group.name).join(", "),
  }));
  if (
    initialPlayer &&
    playerId === String(initialPlayer.id) &&
    !playerOptions.some((option) => option.value === playerId)
  ) {
    playerOptions.unshift({
      value: String(initialPlayer.id),
      label: initialPlayer.gamertag,
      hint: lockedGroup?.name || "",
    });
  }

  const groupOptions = (
    lockedGroup
      ? [{ ...lockedGroup, programmeName: "" }]
      : (selectedPlayer?.groups || []).map((group) => ({
          id: group.id,
          name: group.name,
          programmeName: group.programmeName,
        }))
  ).map((group) => ({
    value: String(group.id),
    label: group.name,
    hint: group.programmeName || "",
  }));

  const levelOptions = [...meta.levels]
    .sort((a, b) => a.level - b.level)
    .map((row) => ({
      value: String(row.level),
      label: `Level ${row.level} — ${row.label}`,
      hint: row.shortLabel,
    }));

  const levelInfo = level ? meta.levels.find((row) => String(row.level) === level) : null;
  const groupName =
    groupOptions.find((group) => group.value === groupId)?.label || "Group";

  const resetPreview = () => {
    setPreview(null);
    setRequestKey("");
    setError("");
  };

  const validateForm = () => {
    if (!playerId) return "Choose a young person.";
    if (!groupId) return "Choose a group.";
    if (level === "") return "Choose a level from 1 to 4.";
    if (description.trim().length < 3) return "Give a reason.";
    return "";
  };

  const loadPreview = async (isRetry = false) => {
    if (!isRetry) {
      const message = validateForm();
      if (message) {
        setError(message);
        return;
      }
    }
    setBusy(true);
    setError("");
    try {
      const result = await cardPreview({
        groupId: Number(groupId),
        playerId: Number(playerId),
        level: Number(level),
        description: description.trim(),
      });
      setPreview(result);
      if (!isRetry) setRequestKey(generateUUID());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to preview card");
    } finally {
      setBusy(false);
    }
  };

  const confirmIssue = async () => {
    if (!preview || !requestKey || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await issueCard({
        groupId: Number(groupId),
        playerId: Number(playerId),
        level: Number(level),
        description: description.trim(),
        previewToken: preview.previewToken,
        idempotencyKey: requestKey,
      });
      const label = preview.autoEscalated
        ? `${preview.cardTypeLabel} escalated to Level 2`
        : `${preview.cardTypeLabel} issued`;
      show(result.created ? label : "Card already recorded", "success");
      onIssued();
      onClose();
    } catch (err) {
      const status = (err as { status?: number })?.status;
      if (status === 409) {
        await loadPreview(true);
        setError("State changed. Review the updated consequences.");
      } else {
        setError(err instanceof Error ? err.message : "Unable to issue card");
      }
    } finally {
      setBusy(false);
    }
  };

  return createPortal(
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.currentTarget === event.target && !busy) onClose();
      }}
    >
      <div
        className="modal behaviour-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="behaviour-card-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="behaviour-modal-head">
          <div>
            <span className="eyebrow">
              {groupName}
              {selectedPlayer ? ` · ${selectedPlayer.gamertag}` : ""}
            </span>
            <h3 id="behaviour-card-title">
              {preview ? "Confirm card" : "Give card"}
            </h3>
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close"
            disabled={busy}
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </div>

        {!preview ? (
          <div className="behaviour-form">
            <div className="behaviour-form-grid">
              <div className="behaviour-field">
                <span>Young person</span>
                <SearchableSelect
                  options={playerOptions}
                  value={playerId}
                  loading={loadingPlayers}
                  ariaLabel="Select young person"
                  placeholder="Search or choose a gamertag…"
                  searchPlaceholder="Search gamertags…"
                  onChange={(next) => {
                    setPlayerId(next);
                    const found = players.find((row) => String(row.id) === next);
                    if (lockedGroup) {
                      setGroupId(String(lockedGroup.id));
                    } else if (found?.groups.length) {
                      setGroupId(String(found.groups[0].id));
                    }
                    resetPreview();
                  }}
                />
              </div>

              <div className="behaviour-field">
                <span>Group</span>
                <SearchableSelect
                  options={groupOptions}
                  value={groupId}
                  disabled={Boolean(lockedGroup) || groupOptions.length <= 1}
                  ariaLabel="Select group"
                  placeholder={
                    selectedPlayer
                      ? "Search or choose a group…"
                      : "Choose a young person first"
                  }
                  searchPlaceholder="Search groups…"
                  onChange={(next) => {
                    setGroupId(next);
                    resetPreview();
                  }}
                />
              </div>
            </div>

            <div className="behaviour-field">
              <span>Level</span>
              <SearchableSelect
                options={levelOptions}
                value={level}
                ariaLabel="Select level"
                placeholder="Choose a level…"
                searchPlaceholder="Search levels…"
                onChange={(next) => {
                  setLevel(next);
                  resetPreview();
                }}
              />
            </div>

            {level === "1" && (
              <p className="behaviour-hint">
                Level 1 is a yellow warning. A second yellow in the same session
                automatically becomes Level 2.
              </p>
            )}
            {levelInfo && level !== "1" && (
              <p className="behaviour-hint">
                <strong>
                  Level {levelInfo.level} · {levelInfo.label}:
                </strong>{" "}
                {levelInfo.description}
              </p>
            )}

            <label className="behaviour-field">
              <span>Reason</span>
              <textarea
                rows={3}
                maxLength={2000}
                value={description}
                placeholder="What happened?"
                onChange={(event) => {
                  setDescription(event.target.value);
                  resetPreview();
                }}
              />
            </label>

            {error && <p className="behaviour-error">{error}</p>}

            <div className="behaviour-modal-actions">
              <Button variant="secondary" disabled={busy} onClick={onClose}>
                Cancel
              </Button>
              <Button
                disabled={busy || loadingPlayers}
                onClick={() => void loadPreview()}
              >
                {busy ? "Checking…" : "Preview consequences"}
              </Button>
            </div>
          </div>
        ) : (
          <div className="behaviour-confirm">
            <div className={`behaviour-confirm-banner ${preview.cardType}`}>
              {preview.cardType === "yellow" ? (
                <AlertTriangle size={18} />
              ) : (
                <ShieldAlert size={18} />
              )}
              <strong>
                {preview.autoEscalated ? "Red Card" : preview.cardTypeLabel} · Level {preview.level} —{" "}
                {preview.levelLabel}
              </strong>
            </div>
            {preview.autoEscalated && (
              <p className="behaviour-error">
                Second yellow card in this session — escalated to Level 2.
              </p>
            )}

            <dl className="behaviour-summary">
              <dt>Player</dt>
              <dd>{preview.player.gamertag}</dd>
              <dt>Group</dt>
              <dd>{preview.group.name}</dd>
              <dt>Card</dt>
              <dd>{preview.cardTypeLabel}</dd>
              <dt>Level</dt>
              <dd>
                Level {preview.level} — {preview.levelLabel}
              </dd>
              <dt>Reason</dt>
              <dd>{preview.description}</dd>
              <dt>Multiplier</dt>
              <dd>
                {preview.multiplierBefore}× →{" "}
                <strong>{preview.multiplierAfter}×</strong>
              </dd>
              <dt>Streak</dt>
              <dd>
                {preview.streakBefore} → <strong>{preview.streakAfter}</strong>
              </dd>
              <dt>Attendance XP</dt>
              <dd>
                {preview.attendanceXpReversal > 0
                  ? `−${preview.attendanceXpReversal} XP`
                  : "No change"}
              </dd>
              <dt>Account status</dt>
              <dd className="behaviour-status-change">
                <StatusPill status={preview.accountStatus} /> →{" "}
                <StatusPill status={preview.accountStatusAfter} />
              </dd>
              {preview.restriction && (
                <>
                  <dt>Consequence</dt>
                  <dd>
                    {preview.restriction.label}
                    {preview.restriction.expiresAt
                      ? " (ends at session close)"
                      : ""}
                    {preview.restriction.requiredRestorative
                      ? " · 1-to-1 required before unlock"
                      : ""}
                  </dd>
                </>
              )}
              <dt>Player warning</dt>
              <dd>Sent automatically when confirmed</dd>
            </dl>

            <p className="behaviour-hint">{preview.levelDescription}</p>
            {error && <p className="behaviour-error">{error}</p>}

            <div className="behaviour-modal-actions">
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => {
                  setPreview(null);
                  setError("");
                }}
              >
                Back
              </Button>
              <Button
                variant={preview.cardType === "red" ? "ghost" : "primary"}
                className={
                  preview.cardType === "red" ? "behaviour-danger-btn" : ""
                }
                disabled={busy}
                onClick={() => void confirmIssue()}
              >
                {busy ? "Issuing…" : "Confirm & issue"}
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
