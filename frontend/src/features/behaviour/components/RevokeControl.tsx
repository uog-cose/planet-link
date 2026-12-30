import { useState, useEffect } from "react";
import { Ban } from "lucide-react";
import { Button } from "../../../components/ui";
import { useToast } from "../../../components/ToastProvider";
import { api } from "../../../api";
import { revokeCard } from "../actions";
import type { Incident } from "../types";

interface Props {
  incidentId: number;
  revoked?: boolean;
  onDone: () => void;
}

export function RevokeControl({ incidentId, revoked, onDone }: Props) {
  const { show } = useToast();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [restorationStatus, setRestorationStatus] = useState<string | null>(null);

  if (revoked) return null;

  // Check restorative session status before enabling revoke
  useEffect(() => {
    void (async () => {
      try {
        const inc = await api<{ incident: Incident }>(
          `/behaviour/incidents/${incidentId}/`,
        );
        const restoration = inc.incident.restoration;
        if (restoration && restoration.status === "outstanding") {
          setRestorationStatus("outstanding");
        } else {
          setRestorationStatus(null);
        }
      } catch {
        setRestorationStatus(null);
      }
    })();
  }, [incidentId]);

  const submit = async () => {
    if (busy) return;
    // Block if outstanding 1-to-1 exists
    if (restorationStatus === "outstanding") {
      setError("Complete the outstanding 1-to-1 before revoking this card.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await revokeCard(incidentId, reason.trim());
      show("Card revoked", "success");
      setOpen(false);
      setReason("");
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to revoke card");
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <Button
        variant="secondary"
        icon={Ban}
        className="behaviour-revoke-btn"
        title="Revoke this card and undo its consequences"
        onClick={() => {
          setOpen(true);
          setError("");
        }}
        disabled={restorationStatus === "outstanding"}
      >
        {restorationStatus === "outstanding"
          ? "Complete 1-to-1 first"
          : "Revoke card"}
      </Button>
    );
  }

  return (
    <div className="behaviour-inline-form behaviour-revoke-form" role="group" aria-label="Revoke card">
      <div className="behaviour-revoke-head">
        <strong>Revoke this card?</strong>
        {restorationStatus === "outstanding" && (
          <span>
            <strong>Complete the outstanding 1-to-1 first</strong>.
            Active consequences and the restoration will be cancelled.
          </span>
        )}
      </div>
      {restorationStatus === "outstanding" && (
        <p className="behaviour-error">
          A 1-to-1 restoration is still outstanding for this incident. Please
          complete the session with the youth worker before revoking the card.
        </p>
      )}
      <textarea
        rows={2}
        maxLength={1000}
        value={reason}
        placeholder="Reason for revoking (optional)…"
        aria-label="Reason for revoking card"
        onChange={(event) => setReason(event.target.value)}
      />
      {error && <p className="behaviour-error">{error}</p>}
      <div className="behaviour-modal-actions">
        <Button
          variant="secondary"
          disabled={busy}
          onClick={() => setOpen(false)}
        >
          Cancel
        </Button>
        <Button
          variant="secondary"
          disabled={busy}
          onClick={submit}
        >
          {busy ? "Revoking…" : "Confirm revoke"}
        </Button>
      </div>
    </div>
  );
}