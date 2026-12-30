import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button, Card } from "../../../components/ui";
import { stats } from "../actions";
import type { StatsResponse } from "../types";

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function AdminBehaviourPanel() {
  const [statsData, setStatsData] = useState<StatsResponse | null>(null);
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    stats()
      .then((result) => {
        if (!cancelled) setStatsData(result);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load reports");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  return (
    <div className="behaviour-panel">
      <div className="behaviour-toolbar">
        <span className="behaviour-muted">
          Reports for the selected programme.
        </span>
        <Button
          variant="secondary"
          icon={RefreshCw}
          onClick={() => setTick((value) => value + 1)}
        >
          Refresh
        </Button>
      </div>
      {error && <p className="behaviour-error">{error}</p>}
      {loading && !statsData ? (
        <p className="behaviour-hint">Loading reports…</p>
      ) : statsData ? (
        <div className="behaviour-stack behaviour-stats">
          <h3 className="behaviour-section-title">Behaviour reports</h3>
          <div className="behaviour-stat-row">
            <span className="behaviour-stat neutral">
              <strong>{statsData.totals.cards}</strong> cards
            </span>
            <span className="behaviour-stat warning">
              <strong>{statsData.totals.yellow}</strong> yellow
            </span>
            <span className="behaviour-stat danger">
              <strong>{statsData.totals.red}</strong> red
            </span>
            <span className="behaviour-stat neutral">
              <strong>{statsData.totals.lockedPlayers}</strong> locked
            </span>
            <span className="behaviour-stat neutral">
              <strong>{statsData.totals.outstandingRestorations}</strong>{" "}
              outstanding 1-to-1s
            </span>
            <span className="behaviour-stat success">
              <strong>{statsData.totals.completedRestorations}</strong> completed
            </span>
            <span className="behaviour-stat danger">
              <strong>−{statsData.totals.reversedXp}</strong> XP reversed
            </span>
          </div>

          <div className="behaviour-report-grid">
            <Card className="behaviour-list-card">
              <h4>By level</h4>
              <ul className="behaviour-events">
                {statsData.byLevel.map((row) => (
                  <li key={row.level}>
                    <span>
                      Level {row.level} — {row.label}
                    </span>
                    <strong>{row.count}</strong>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="behaviour-list-card">
              <h4>By group</h4>
              <ul className="behaviour-events">
                {statsData.byGroup.length === 0 && (
                  <li className="behaviour-muted">No incidents</li>
                )}
                {statsData.byGroup.map((row) => (
                  <li key={row.groupId}>
                    <span>{row.groupName}</span>
                    <strong>
                      {row.cards} cards · −{row.reversedXp} XP
                    </strong>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="behaviour-list-card">
              <h4>By issuer</h4>
              <ul className="behaviour-events">
                {statsData.byWorker.length === 0 && (
                  <li className="behaviour-muted">No incidents</li>
                )}
                {statsData.byWorker.map((row) => (
                  <li key={row.workerId}>
                    <span>{row.workerName || row.username}</span>
                    <strong>{row.cards}</strong>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <Card className="behaviour-list-card">
            <h4>Attendance point reversals</h4>
            {statsData.missingPointAudit.length === 0 ? (
              <p className="behaviour-muted">No attendance XP reversed.</p>
            ) : (
              <div className="behaviour-table-wrap">
                <table className="behaviour-table">
                  <thead>
                    <tr>
                      <th>Player</th>
                      <th>Group</th>
                      <th>Card</th>
                      <th>Session</th>
                      <th>Issued by</th>
                      <th>XP</th>
                      <th>When</th>
                    </tr>
                  </thead>
                  <tbody>
                    {statsData.missingPointAudit.map((row) => (
                      <tr key={row.incidentId}>
                        <td>{row.player}</td>
                        <td>{row.groupName}</td>
                        <td>
                          {row.cardType} · L{row.level}
                        </td>
                        <td>{row.sessionDate}</td>
                        <td>{row.issuedBy}</td>
                        <td>−{row.amount}</td>
                        <td>{formatDate(row.issuedAt)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      ) : null}
    </div>
  );
}
