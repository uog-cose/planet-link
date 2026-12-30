import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { CheckCircle2, RefreshCw, RotateCcw, ShieldX, X } from "lucide-react";
import { Button, Card, EmptyState } from "../../../components/ui";
import { useToast } from "../../../components/ToastProvider";
import { completeRestoration, reopenRestoration, revokeCard, restorations } from "../actions";
import type { RestorationRow } from "../types";
import { RestorativeBadge } from "./StatusPill";
import { SearchableSelect } from "./SearchableSelect";

function formatDate(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function RestorationPanel() {
  const { show } = useToast();
  const [items, setItems] = useState<RestorationRow[]>([]);
  const [statusFilter, setStatusFilter] = useState("outstanding");
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [promptRow, setPromptRow] = useState<RestorationRow | null>(null);
  const [promptBusy, setPromptBusy] = useState<"revoke" | "reopen" | null>(null);
  const [promptError, setPromptError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    restorations({ status: statusFilter === "all" ? undefined : statusFilter })
      .then((result) => {
        if (!cancelled) setItems(result.items || []);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load restorations");
        setItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter, tick]);

  const complete = async (row: RestorationRow) => {
    if (busyId) return;
    setBusyId(row.id);
    setError("");
    try {
      await completeRestoration(row.id, (notes[row.id] || "").trim());
      show("1-to-1 completed", "success");
      setNotes((current) => ({ ...current, [row.id]: "" }));
      setPromptError("");
      setPromptRow(row);
      setTick((value) => value + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to complete 1-to-1");
    } finally {
      setBusyId(null);
    }
  };

  const doRevoke = async () => {
    if (!promptRow || promptBusy) return;
    setPromptBusy("revoke");
    setPromptError("");
    try {
      await revokeCard(promptRow.incidentId, "1-to-1 completed");
      show("Card revoked", "success");
      setPromptRow(null);
      setTick((value) => value + 1);
    } catch (err) {
      setPromptError(err instanceof Error ? err.message : "Unable to revoke card");
    } finally {
      setPromptBusy(null);
    }
  };

  const doArrangeAnother = async () => {
    if (!promptRow || promptBusy) return;
    setPromptBusy("reopen");
    setPromptError("");
    try {
      await reopenRestoration(promptRow.id, "Another 1-to-1 arranged");
      show("Another 1-to-1 arranged", "success");
      setPromptRow(null);
      setTick((value) => value + 1);
    } catch (err) {
      setPromptError(err instanceof Error ? err.message : "Unable to arrange another 1-to-1");
    } finally {
      setPromptBusy(null);
    }
  };

  return (
    <div className="behaviour-panel">
      <div className="behaviour-toolbar">
        <div className="behaviour-filter-field behaviour-filter-inline">
          <span>Show</span>
          <SearchableSelect
            options={[
              { value: "outstanding", label: "Outstanding 1-to-1s" },
              { value: "completed", label: "Completed 1-to-1s" },
              { value: "all", label: "All 1-to-1s" },
            ]}
            value={statusFilter}
            ariaLabel="Filter 1-to-1s by status"
            placeholder="Outstanding 1-to-1s"
            onChange={setStatusFilter}
          />
        </div>
        <div className="behaviour-toolbar-actions">
          <Button
            variant="secondary"
            icon={RefreshCw}
            className="behaviour-icon-btn"
            aria-label="Refresh"
            title="Refresh"
            onClick={() => setTick((value) => value + 1)}
          />
        </div>
      </div>

      {error && <p className="behaviour-error">{error}</p>}

      {loading && items.length === 0 ? (
        <p className="behaviour-hint">Loading restorations…</p>
      ) : items.length === 0 ? (
        <EmptyState
          icon={CheckCircle2}
          title="No 1-to-1s"
          body="Restorative sessions for Level 3 and 4 cards appear here."
        />
      ) : (
        <div className="behaviour-stack">
          {items.map((row) => (
            <Card key={row.id} className="behaviour-list-card">
              <div className="behaviour-list-head">
                <div>
                  <strong>{row.player.gamertag}</strong>
                  <span className="behaviour-muted">
                    {" "}
                    · {row.group.name} · Level {row.level} {row.levelLabel}
                  </span>
                </div>
                <RestorativeBadge status={row.status} />
              </div>
              <p className="behaviour-muted">
                Card issued {formatDate(row.issuedAt)}
                {row.status === "completed"
                  ? ` · Completed by ${row.completedBy || "staff"} · ${formatDate(row.completedAt)}${row.notes ? ` · ${row.notes}` : ""}`
                  : ""}
              </p>
              {row.status === "outstanding" && (
                <div className="behaviour-inline-form">
                  <textarea
                    rows={2}
                    maxLength={2000}
                    placeholder="1-to-1 notes (optional)…"
                    value={notes[row.id] || ""}
                    onChange={(event) =>
                      setNotes((current) => ({
                        ...current,
                        [row.id]: event.target.value,
                      }))
                    }
                  />
                  <div className="behaviour-modal-actions">
                    <Button
                      icon={CheckCircle2}
                      disabled={busyId === row.id}
                      onClick={() => void complete(row)}
                    >
                      {busyId === row.id ? "Saving…" : "Complete 1-to-1"}
                    </Button>
                  </div>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      {promptRow &&
        createPortal(
          <div
            className="modal-backdrop"
            role="presentation"
            onMouseDown={(event) => {
              if (event.currentTarget === event.target && !promptBusy) {
                setPromptRow(null);
                setPromptError("");
              }
            }}
          >
            <div
              className="modal behaviour-modal"
              role="dialog"
              aria-modal="true"
              aria-labelledby="restoration-followup-title"
              onMouseDown={(event) => event.stopPropagation()}
            >
              <div className="behaviour-modal-head">
                <div>
                  <span className="eyebrow">{promptRow.player.gamertag}</span>
                  <h3 id="restoration-followup-title">1-to-1 completed</h3>
                </div>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="Close"
                  disabled={!!promptBusy}
                  onClick={() => {
                    setPromptRow(null);
                    setPromptError("");
                  }}
                >
                  <X size={18} />
                </button>
              </div>

              <div className="behaviour-confirm">
                <div className="behaviour-confirm-banner success" style={{ background: "#f0fdf4", borderColor: "#bbf7d0", color: "#166534" }}>
                  <CheckCircle2 size={18} />
                  <strong>Choose next step for this card</strong>
                </div>
                <p className="behaviour-muted" style={{ margin: 0 }}>
                  Revoke the card now, or add another 1-to-1 session.
                </p>
                {promptError && <p className="behaviour-error">{promptError}</p>}
                <div className="behaviour-modal-actions" style={{ justifyContent: "stretch", gap: 10, flexWrap: "wrap" }}>
                  <Button
                    variant="secondary"
                    icon={RotateCcw}
                    disabled={!!promptBusy}
                    onClick={() => void doArrangeAnother()}
                  >
                    {promptBusy === "reopen" ? "Saving…" : "Add another 1-to-1"}
                  </Button>
                  <Button
                    icon={ShieldX}
                    className="behaviour-danger-btn"
                    disabled={!!promptBusy}
                    onClick={() => void doRevoke()}
                  >
                    {promptBusy === "revoke" ? "Revoking…" : "Revoke card"}
                  </Button>
                </div>
                <div className="behaviour-modal-actions">
                  <Button
                    variant="secondary"
                    disabled={!!promptBusy}
                    onClick={() => {
                      setPromptRow(null);
                      setPromptError("");
                    }}
                  >
                    Not now
                  </Button>
                </div>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}
