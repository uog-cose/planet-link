import { useEffect, useState } from "react";
import { Ban, RefreshCw, Search, ShieldAlert, X } from "lucide-react";
import { Button, Card, EmptyState } from "../../../components/ui";
import { assignments, groupsOverview, incidents } from "../actions";
import type { Incident } from "../types";
import { RevokeControl } from "./RevokeControl";
import { SearchableSelect } from "./SearchableSelect";
import { CardBadge, RestorativeBadge } from "./StatusPill";

interface Props {
  role: "worker" | "admin";
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function IncidentFeed({ role }: Props) {
  const [items, setItems] = useState<Incident[]>([]);
  const [count, setCount] = useState(0);
  const [groups, setGroups] = useState<{ id: number; name: string }[]>([]);
  const [workers, setWorkers] = useState<
    { id: number; name: string; username: string }[]
  >([]);
  const [q, setQ] = useState("");
  const [groupId, setGroupId] = useState("");
  const [workerId, setWorkerId] = useState("");
  const [cardType, setCardType] = useState("");
  const [level, setLevel] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  useEffect(() => {
    let cancelled = false;
    const loadOptions = role === "admin" ? assignments() : groupsOverview();
    loadOptions
      .then((result) => {
        if (cancelled) return;
        if ("groups" in result) {
          setGroups(
            result.groups.map((group) => ({ id: group.id, name: group.name })),
          );
          if ("workers" in result) {
            setWorkers(result.workers);
          }
        }
      })
      .catch(() => {
        // Filters remain usable without options.
      });
    return () => {
      cancelled = true;
    };
  }, [role]);

  useEffect(() => {
    setPage(1);
  }, [q, groupId, workerId, cardType, level, dateFrom, dateTo]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    incidents({
      q: q.trim() || undefined,
      groupId: groupId ? Number(groupId) : undefined,
      workerId: workerId ? Number(workerId) : undefined,
      cardType: cardType || undefined,
      level: level ? Number(level) : undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      page,
      pageSize,
    })
      .then((result) => {
        if (cancelled) return;
        setItems(result.items || []);
        setCount(result.count || 0);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load incidents");
        setItems([]);
        setCount(0);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [q, groupId, workerId, cardType, level, dateFrom, dateTo, tick, page]);

  const hasFilters =
    q.trim() !== "" ||
    groupId !== "" ||
    workerId !== "" ||
    cardType !== "" ||
    level !== "" ||
    dateFrom !== "" ||
    dateTo !== "";

  const clearFilters = () => {
    setQ("");
    setGroupId("");
    setWorkerId("");
    setCardType("");
    setLevel("");
    setDateFrom("");
    setDateTo("");
  };

  return (
    <div className="behaviour-panel">
      <div className="behaviour-toolbar">
        <label className="behaviour-search-field">
          <Search size={16} />
          <input
            value={q}
            onChange={(event) => setQ(event.target.value)}
            placeholder="Search player, group, issuer…"
            aria-label="Search incidents"
          />
        </label>
        <div className="behaviour-toolbar-actions">
          <span className="behaviour-session-chip">
            {loading ? "Loading…" : `${count} incident${count === 1 ? "" : "s"}`}
          </span>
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

      <div className="behaviour-filter-bar" aria-label="Incident filters">
        <div className="behaviour-filter-field">
          <span>Group</span>
          <SearchableSelect
            options={groups.map((group) => ({
              value: String(group.id),
              label: group.name,
            }))}
            value={groupId}
            clearable
            ariaLabel="Group filter"
            placeholder="All groups"
            searchPlaceholder="Search groups…"
            onChange={setGroupId}
          />
        </div>
        {role === "admin" && (
          <div className="behaviour-filter-field">
            <span>Youth worker</span>
            <SearchableSelect
              options={workers.map((worker) => ({
                value: String(worker.id),
                label: worker.name || worker.username,
              }))}
              value={workerId}
              clearable
              ariaLabel="Worker filter"
              placeholder="All youth workers"
              searchPlaceholder="Search youth workers…"
              onChange={setWorkerId}
            />
          </div>
        )}
        <div className="behaviour-filter-field">
          <span>Card</span>
          <SearchableSelect
            options={[
              { value: "yellow", label: "Yellow" },
              { value: "red", label: "Red" },
            ]}
            value={cardType}
            clearable
            ariaLabel="Card type filter"
            placeholder="All cards"
            onChange={setCardType}
          />
        </div>
        <div className="behaviour-filter-field">
          <span>Level</span>
          <SearchableSelect
            options={[
              { value: "1", label: "L1" },
              { value: "2", label: "L2" },
              { value: "3", label: "L3" },
              { value: "4", label: "L4" },
            ]}
            value={level}
            clearable
            ariaLabel="Level filter"
            placeholder="All levels"
            onChange={setLevel}
          />
        </div>
        <label className="behaviour-filter-field">
          <span>From</span>
          <input
            type="date"
            value={dateFrom}
            aria-label="From date"
            onChange={(event) => setDateFrom(event.target.value)}
          />
        </label>
        <label className="behaviour-filter-field">
          <span>To</span>
          <input
            type="date"
            value={dateTo}
            aria-label="To date"
            onChange={(event) => setDateTo(event.target.value)}
          />
        </label>
        {hasFilters && (
          <Button
            variant="ghost"
            icon={X}
            className="behaviour-clear-btn"
            onClick={clearFilters}
          >
            Clear filters
          </Button>
        )}
      </div>

      {error && <p className="behaviour-error">{error}</p>}

      {!loading && items.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No incidents"
          body="No behaviour cards match these filters."
        />
      ) : (
        <div className="behaviour-stack">
          {items.map((incident) => (
            <Card key={incident.id} className="behaviour-list-card">
              <div className="behaviour-list-head">
                <div className="behaviour-player-meta">
                  <CardBadge
                    cardType={incident.cardType}
                    level={incident.level}
                    autoEscalated={incident.autoEscalated}
                  />
                  <strong>{incident.player.gamertag}</strong>
                  {incident.revoked && (
                    <span className="behaviour-badge neutral">
                      <Ban size={13} /> Revoked
                    </span>
                  )}
                  {incident.restoration && !incident.revoked && (
                    <RestorativeBadge status={incident.restoration.status} />
                  )}
                </div>
                <span className="behaviour-muted">
                  {formatDate(incident.issuedAt)}
                </span>
              </div>
              <p className="behaviour-incident-meta">
                {incident.category ? `${incident.category} · ` : ""}
                {incident.group.name} · Session {incident.sessionDate} · Issued by{" "}
                {incident.issuedBy.name || incident.issuedBy.username}
              </p>
              {incident.revoked && (
                <p className="behaviour-revoked-note">
                  Revoked by {incident.revokedBy || "staff"} ·{" "}
                  {formatDate(incident.revokedAt || "")}
                  {incident.revokeReason ? ` · ${incident.revokeReason}` : ""}
                </p>
              )}
              <p>{incident.description}</p>
              <p className="behaviour-incident-meta">
                Level {incident.level} — {incident.levelLabel} · Multiplier{" "}
                {incident.multiplierBefore}× → {incident.multiplierAfter}× · Streak{" "}
                {incident.streakBefore} → {incident.streakAfter}
                {incident.attendanceXpReversed > 0
                  ? ` · Reversed −${incident.attendanceXpReversed} XP`
                  : ""}
                {incident.restriction
                  ? ` · ${incident.restriction.label}${
                      incident.restriction.endedAt ? " (ended)" : ""
                    }`
                  : ""}
              </p>
              {!incident.revoked && (
                <div className="behaviour-incident-footer">
                  <RevokeControl
                    incidentId={incident.id}
                    revoked={incident.revoked}
                    onDone={() => setTick((value) => value + 1)}
                  />
                </div>
              )}
            </Card>
          ))}
          {count > pageSize && (
            <div className="behaviour-pagination" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginTop: 8 }}>
              <Button
                variant="secondary"
                disabled={page <= 1 || loading}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </Button>
              <span className="behaviour-muted">
                Page {page} of {Math.max(1, Math.ceil(count / pageSize))}
              </span>
              <Button
                variant="secondary"
                disabled={page >= Math.max(1, Math.ceil(count / pageSize)) || loading}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
