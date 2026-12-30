import {
  AlertTriangle,
  CheckCircle2,
  LockKeyhole,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { AccountStatus, CardType } from "../types";

export type Tone = "neutral" | "warning" | "danger" | "success";

export function statusTone(status: AccountStatus): Tone {
  if (!status.restricted) return "neutral";
  if (status.code === "session_cooldown") return "warning";
  return "danger";
}

export function StatusPill({ status }: { status: AccountStatus }) {
  const tone = statusTone(status);
  const Icon =
    tone === "warning"
      ? AlertTriangle
      : tone === "danger"
        ? LockKeyhole
        : CheckCircle2;
  return (
    <span className={`behaviour-badge ${tone}`}>
      <Icon size={13} /> {status.label}
    </span>
  );
}

export function CardBadge({
  cardType,
  level,
  autoEscalated = false,
}: {
  cardType: CardType;
  level: number;
  autoEscalated?: boolean;
}) {
  const Icon = cardType === "yellow" ? AlertTriangle : ShieldAlert;
  return (
    <span className={`behaviour-badge ${cardType === "yellow" ? "warning" : "danger"}`}>
      <Icon size={13} /> {cardType === "yellow" ? "Yellow" : "Red"} · L{level}
      {autoEscalated ? " ↑" : ""}
    </span>
  );
}

export function RestorativeBadge({
  status,
}: {
  status: "outstanding" | "completed" | "cancelled";
}) {
  if (status === "completed") {
    return (
      <span className="behaviour-badge success">
        <CheckCircle2 size={13} /> Completed
      </span>
    );
  }
  if (status === "cancelled") {
    return (
      <span className="behaviour-badge neutral">
        <XCircle size={13} /> Cancelled
      </span>
    );
  }
  return (
    <span className="behaviour-badge warning">
      <AlertTriangle size={13} /> Outstanding
    </span>
  );
}
