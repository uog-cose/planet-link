import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Ban, CheckCircle2, History, LockKeyhole, X } from "lucide-react";
import { Button, EmptyState } from "../../../components/ui";
import { useToast } from "../../../components/ToastProvider";
import {
  completeRestoration,
  playerTimeline,
  unlockRestriction,
} from "../actions";
import type { Incident, PlayerTimelineResponse } from "../types";
import { RevokeControl } from "./RevokeControl";
import { CardBadge, RestorativeBadge, StatusPill } from "./StatusPill";

interface Props {
  open: boolean;
  playerId: number | null;
  gamertag?: string;
  onClose: () => void;
  onChanged?: () => void;
}

function formatDate(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function PlayerTimelineModal({
  open,
  playerId,
  gamertag,
  onClose,
  onChanged,
}: Props) {
  const { show } = useToast();
  const [timeline, setTimeline] = useState<PlayerTimelineResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState<{
    incidentId: number;
    kind: "restore" | "unlock";
    targetId: number;
  } | null>(null);
  const [note, setNote] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 10;

  const load = useCallback(async (p = 1) => {
    if (!playerId) return;
    setLoading(true);
    setError("");
    try {
      setTimeline(await playerTimeline(playerId, { page: p, pageSize }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load timeline");
    } finally {
      setLoading(false);
    }
  }, [playerId]);

  useEffect(() => {
    if (!open || !playerId) return;
    setTimeline(null);
    setForm(null);
    setNote("");
    setPage(1);
    void load(1);
  }, [open, playerId, load]);

  if (!open || !playerId) return null;

  const submitAction = async () => {
    if (!form || busy) return;
    if (note.trim().length < 3) {
      setError("Add a short note or reason.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (form.kind === "restore") {
        await completeRestoration(form.targetId, note.trim());
        show("1-to-1 completed", "success");
      } else {
        await unlockRestriction(form.targetId, note.trim());
        show("Restriction unlocked", "success");
      }
      setForm(null);
      setNote("");
      await load(page);
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save");
    } finally {
      setBusy(false);
    }
  };

  const renderActions = (incident: Incident) => {
    const restriction = incident.restriction;
    const restoration = incident.restoration;
    if (!restriction || incident.revoked) return null;
    const completed =
      !restriction.requiredRestorative ||
      restoration?.status === "completed";
    const restoreOpen =
      form?.incidentId === incident.id && form.kind === "restore";
    const unlockOpen =
      form?.incidentId === incident.id && form.kind === "unlock";

    return (
      <div className="behaviour-incident-actions">
        {restoration && restoration.status === "outstanding" && (
          <Button
            variant="secondary"
            icon={CheckCircle2}
            disabled={busy}
            onClick={() => {
              setForm({
                incidentId: incident.id,
                kind: "restore",
                targetId: restoration.id,
              });
              setNote("");
              setError("");
            }}
          >
            Complete 1-to-1
          </Button>
        )}
        {!restriction.endedAt && (
          <Button
            variant="secondary"
            icon={LockKeyhole}
            disabled={busy || !completed}
            title={
              completed
                ? "Unlock restriction"
                : "Complete the required 1-to-1 first"
            }
            onClick={() => {
              setForm({
                incidentId: incident.id,
                kind: "unlock",
                targetId: restriction.id,
              });
              setNote("");
              setError("");
            }}
          >
            Unlock
          </Button>
        )}
        {restoreOpen && (
          <div className="behaviour-inline-form">
            <textarea
              rows={2}
              value={note}
              maxLength={2000}
              placeholder="1-to-1 notes…"
              onChange={(event) => setNote(event.target.value)}
            />
            <div className="behaviour-modal-actions">
              <Button variant="secondary" disabled={busy} onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button disabled={busy} onClick={() => void submitAction()}>
                {busy ? "Saving…" : "Save 1-to-1"}
              </Button>
            </div>
          </div>
        )}
        {unlockOpen && (
          <div className="behaviour-inline-form">
            <textarea
              rows={2}
              value={note}
              maxLength={1000}
              placeholder="Reason for unlock…"
              onChange={(event) => setNote(event.target.value)}
            />
            <div className="behaviour-modal-actions">
              <Button variant="secondary" disabled={busy} onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button disabled={busy} onClick={() => void submitAction()}>
                {busy ? "Saving…" : "Confirm unlock"}
              </Button>
            </div>
          </div>
        )}
      </div>
    );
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
        className="modal behaviour-modal behaviour-timeline-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="behaviour-timeline-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="behaviour-modal-head">
          <div>
            <span className="eyebrow">
              <History size={13} /> Behaviour timeline
            </span>
            <h3 id="behaviour-timeline-title">
              {timeline?.player.gamertag || gamertag || "Player"}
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

        {loading && !timeline ? (
          <p className="behaviour-hint">Loading…</p>
        ) : error && !timeline ? (
          <p className="behaviour-error">{error}</p>
        ) : timeline ? (
          <div className="behaviour-timeline">
            <div className="behaviour-timeline-summary">
              <span>Account status</span>
              <StatusPill status={timeline.accountStatus} />
            </div>
            {timeline.hiddenRestrictions && (
              <p className="behaviour-hint">
                Some active restrictions come from outside your accessible groups.
              </p>
            )}
            {error && <p className="behaviour-error">{error}</p>}
            {timeline.incidents.length === 0 ? (
              <EmptyState title="No incidents" body="No behaviour cards recorded." />
            ) : (
              <>
              {timeline.incidents.map((incident) => (
                <article key={incident.id} className="behaviour-incident">
                  <header className="behaviour-incident-head">
                    <CardBadge
                      cardType={incident.cardType}
                      level={incident.level}
                      autoEscalated={incident.autoEscalated}
                    />
                    {incident.revoked && (
                      <span className="behaviour-badge neutral">
                        <Ban size={13} /> Revoked
                      </span>
                    )}
                    <span className="behaviour-muted">
                      {formatDate(incident.issuedAt)}
                    </span>
                  </header>
                  <p className="behaviour-incident-meta">
                    {incident.category ? `${incident.category} · ` : ""}
                    {incident.group.name} · Session {incident.sessionDate} · Issued
                    by {incident.issuedBy.name || incident.issuedBy.username}
                  </p>
                  {incident.revoked && (
                    <p className="behaviour-revoked-note">
                      Revoked by {incident.revokedBy || "staff"} ·{" "}
                      {formatDate(incident.revokedAt)}
                      {incident.revokeReason ? ` · ${incident.revokeReason}` : ""}
                    </p>
                  )}
                  <p>
                    <strong>Reason:</strong> {incident.description}
                  </p>
                  <p className="behaviour-incident-meta">
                    Level {incident.level} — {incident.levelLabel} · Multiplier{" "}
                    {incident.multiplierBefore}× → {incident.multiplierAfter}× ·
                    Streak {incident.streakBefore} → {incident.streakAfter}
                    {incident.attendanceXpReversed > 0
                      ? ` · Reversed −${incident.attendanceXpReversed} XP`
                      : ""}
                  </p>
                  {incident.autoEscalated && (
                    <p className="behaviour-incident-meta">
                      Auto-escalated from a second yellow card in the same session.
                    </p>
                  )}

                  {incident.restoration && (
                    <div className="behaviour-subsection">
                      <div className="behaviour-subsection-head">
                        <strong>1-to-1 restoration</strong>
                        <RestorativeBadge status={incident.restoration.status} />
                      </div>
                      {incident.restoration.status === "completed" ? (
                        <p className="behaviour-muted">
                          Completed by {incident.restoration.completedBy || "staff"} ·{" "}
                          {formatDate(incident.restoration.completedAt)}
                          {incident.restoration.notes
                            ? ` · ${incident.restoration.notes}`
                            : ""}
                        </p>
                      ) : incident.restoration.status === "cancelled" ? (
                        <p className="behaviour-muted">
                          Cancelled because the card was revoked.
                        </p>
                      ) : (
                        <p className="behaviour-muted">Required before unlock.</p>
                      )}
                    </div>
                  )}

                  {incident.restriction && (
                    <div className="behaviour-subsection">
                      <div className="behaviour-subsection-head">
                        <strong>{incident.restriction.label}</strong>
                        <span
                          className={`behaviour-badge ${
                            incident.restriction.endedAt ? "neutral" : "danger"
                          }`}
                        >
                          {incident.restriction.endedAt ? "Ended" : "Active"}
                        </span>
                      </div>
                      {incident.restriction.endedAt ? (
                        <p className="behaviour-muted">
                          {incident.restriction.endReason === "unlocked"
                            ? `Unlocked by ${incident.restriction.endedBy || "staff"}: ${incident.restriction.unlockReason}`
                            : incident.restriction.endReason === "revoked"
                              ? `Card revoked by ${incident.restriction.endedBy || "staff"}: ${incident.restriction.unlockReason}`
                              : `Ended: ${incident.restriction.endReason || "expired"}`}{" "}
                          · {formatDate(incident.restriction.endedAt)}
                        </p>
                      ) : (
                        <p className="behaviour-muted">
                          {incident.restriction.expiresAt
                            ? `Ends ${formatDate(incident.restriction.expiresAt)}`
                            : "Until unlocked"}
                          {incident.restriction.requiredRestorative
                            ? " · 1-to-1 required"
                            : ""}
                        </p>
                      )}
                      {incident.restriction.eventHistory.length > 0 && (
                        <ul className="behaviour-events">
                          {incident.restriction.eventHistory.map((event) => (
                            <li key={event.id}>
                              <span>{event.label}</span>
                              <span className="behaviour-muted">
                                {event.actor ? `${event.actor} · ` : ""}
                                {formatDate(event.at)}
                                {event.note ? ` · ${event.note}` : ""}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                  {!incident.revoked && (
                    <div className="behaviour-incident-footer">
                      {incident.restriction ? renderActions(incident) : null}
                      <RevokeControl
                        incidentId={incident.id}
                        revoked={incident.revoked}
                        onDone={() => {
                          void load();
                          onChanged?.();
                        }}
                      />
                    </div>
                  )}
                </article>
              ))}
              {timeline.count > pageSize && (
                <div className="behaviour-pagination" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginTop: 8 }}>
                  <Button
                    variant="secondary"
                    disabled={page <= 1 || loading}
                    onClick={() => {
                      const next = Math.max(1, page - 1);
                      setPage(next);
                      void load(next);
                    }}
                  >
                    Previous
                  </Button>
                  <span className="behaviour-muted">
                    Page {page} of {Math.max(1, Math.ceil(timeline.count / pageSize))}
                  </span>
                  <Button
                    variant="secondary"
                    disabled={page >= Math.max(1, Math.ceil(timeline.count / pageSize)) || loading}
                    onClick={() => {
                      const next = page + 1;
                      setPage(next);
                      void load(next);
                    }}
                  >
                    Next
                  </Button>
                </div>
              )}
              </>
            )}
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}
