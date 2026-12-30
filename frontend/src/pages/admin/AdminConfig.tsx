import { STATIC_COLORS } from "../../theme/colors";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api";
import { Link } from "react-router-dom";
import { t } from "../../i18n";
import { Button, Card, ConfirmDialog } from "../../components/ui";
import { CollapsibleCard } from "../../components/CollapsibleCard";
import {
  Save,
  Target,
  Plus,
  Trash2,
  Flame,
  Eye,
  RefreshCw,
  Bell,
  Users,
} from "lucide-react";
import { CalendarField } from "../../components/CalendarField";
import { Toggle } from "../../components/Toggle";
import { Toast } from "../../components/Toast";

const cleanNumber = (v: string) =>
  v.replace(/[^0-9]/g, "").replace(/^0+(?=\d)/, "");

function ConfigSkeleton() {
  return (
    <div className="grid-2">
      <Card className="skeleton-card">
        <span className="skeleton-line" />
        <span className="skeleton-line short" />
        <span className="skeleton-block" />
      </Card>
      <Card className="skeleton-card">
        <span className="skeleton-line" />
        <span className="skeleton-line short" />
        <span className="skeleton-block" />
      </Card>
    </div>
  );
}

export function AdminConfig() {
  const [p, setP] = useState<any>(null);
  const [date, setDate] = useState("");
  const [msg, setMsg] = useState("");
  const [visibilityMsg, setVisibilityMsg] = useState("");
  const [loadError, setLoadError] = useState("");
  const [configSearch, setConfigSearch] = useState("");
  const [attendanceTargets, setAttendanceTargets] = useState<any>(null);
  const [attendanceTargetType, setAttendanceTargetType] = useState<"group" | "person">("group");
  const [attendanceTargetId, setAttendanceTargetId] = useState("");
  const [attendanceTargetDays, setAttendanceTargetDays] = useState<number[]>([]);
  const [attendanceOverride, setAttendanceOverride] = useState(true);
  const [attendanceScheduleMessage, setAttendanceScheduleMessage] = useState("");
  const [restoreProfileId, setRestoreProfileId] = useState("");
  const [restoreDate, setRestoreDate] = useState("");
  const [restoreReason, setRestoreReason] = useState("");
  const [restoreMessage, setRestoreMessage] = useState("");
  const [rungs, setRungs] = useState<any[]>([]);
  const [deletedRungIds, setDeletedRungIds] = useState<number[]>([]);
  const [rungMsg, setRungMsg] = useState("");
  const [rungBusy, setRungBusy] = useState(false);
  const rungSnapshotRef = useRef<Record<number, string>>({});
  const tempRungIdRef = useRef(-1);

  const initialSnapshot = useRef("");
  const [confirm, setConfirm] = useState<null | {
    kind: "save" | "visibility" | "removeMilestone" | "removeStreak";
    id?: number;
  }>(null);

  async function loadConfig() {
    const r = await api<any>("/admin/config/");
    const x = Array.isArray(r.programmes) ? r.programmes[0] : null;
    if (!x) throw new Error(t("noActiveInstance"));
    setP({
      ...x,
      milestones: Array.isArray(x.milestones) ? x.milestones : [],
      rewards: Array.isArray(x.rewards) ? x.rewards : [],
      streak_rules: Array.isArray(x.streak_rules) ? x.streak_rules : [],
      login_reward_config: x.login_reward_config || { enabled: true, daily_xp: 10, timezone: 'Europe/London', milestones: [{days:2,bonus_xp:20},{days:3,bonus_xp:30},{days:5,bonus_xp:75},{days:7,bonus_xp:150}] },
      group_scoring_config: x.group_scoring_config || { minimum_group_size: 2, ranking_periods: ['weekly', 'monthly', 'overall'] },
      attendance_config: x.attendance_config?.default_days ? x.attendance_config : { default_days: [0, 1, 2, 3, 4, 5, 6] },
      public_config: x.public_config || {},
    });
    setDate(x.starts || "");
    initialSnapshot.current = JSON.stringify({ ...x, starts: x.starts || "" });
  }

  useEffect(() => {
    loadConfig().catch((e) =>
      setLoadError(e instanceof Error ? e.message : t("errorBody")),
    );
  }, []);

  useEffect(() => {
    if (!p?.id) return;
    api<any>("/attendance/schedule/").then(setAttendanceTargets).catch(() => setAttendanceTargets(null));
  }, [p?.id]);

  function rungPayload(row: any) {
    return {
      programmeId: p?.id,
      groupId: "individual",
      name: String(row.name || "").trim(),
      xp: Number(row.xp),
      bonusXp: Number(row.bonusXp || 0),
      rewardId: row.rewardId ? Number(row.rewardId) : null,
      active: row.active !== false,
    };
  }

  function rungSignature(row: any) {
    return JSON.stringify(rungPayload(row));
  }

  async function loadRungs(programmeId: number) {
    setRungMsg("");
    try {
      const r = await api<any>(
        `/level-rungs/?programmeId=${programmeId}&groupId=individual`,
      );
      const items = Array.isArray(r.items) ? r.items : [];
      setRungs(items);
      setDeletedRungIds([]);
      rungSnapshotRef.current = Object.fromEntries(
        items
          .filter((item: any) => item?.id != null)
          .map((item: any) => [item.id, rungSignature(item)]),
      );
    } catch (e) {
      setRungMsg(e instanceof Error ? e.message : t("errorBody"));
    }
  }

  useEffect(() => {
    if (p?.id) loadRungs(p.id);
  }, [p?.id]);

  function addRungRow() {
    const tempId = tempRungIdRef.current--;
    setRungs((prev) => [
      ...prev,
      {
        id: null,
        _tempId: tempId,
        name: "",
        xp: "",
        bonusXp: 0,
        rewardId: null,
        active: true,
      },
    ]);
  }

  function updateRungRow(key: number, patch: Record<string, any>) {
    setRungs((prev) =>
      prev.map((item) =>
        (item.id ?? item._tempId) === key ? { ...item, ...patch } : item,
      ),
    );
  }

  function removeRungRow(row: any) {
    const key = row.id ?? row._tempId;
    if (row.id != null) {
      setDeletedRungIds((prev) =>
        prev.includes(row.id) ? prev : [...prev, row.id],
      );
    }
    setRungs((prev) =>
      prev.filter((item) => (item.id ?? item._tempId) !== key),
    );
  }

  async function saveRungs() {
    if (!p?.id || rungBusy) return;
    const rows = rungs.filter(
      (row) =>
        row.id != null ||
        String(row.name || "").trim() ||
        String(row.xp ?? "") !== "",
    );
    for (const row of rows) {
      if (!String(row.name || "").trim()) {
        setRungMsg("Each level rung needs a name.");
        return;
      }
      const xp = Number(row.xp);
      if (!Number.isFinite(xp) || xp < 1) {
        setRungMsg("Each level rung needs a positive XP threshold.");
        return;
      }
    }
    setRungBusy(true);
    setRungMsg("");
    let mutated = false;
    try {
      for (const id of deletedRungIds) {
        await api<any>(`/level-rungs/${id}/`, { method: "DELETE" });
        mutated = true;
      }
      for (const row of rows) {
        if (row.id != null) {
          if (rungSignature(row) === rungSnapshotRef.current[row.id]) continue;
          await api<any>(`/level-rungs/${row.id}/`, {
            method: "PATCH",
            body: JSON.stringify(rungPayload(row)),
          });
          mutated = true;
        } else {
          await api<any>("/level-rungs/", {
            method: "POST",
            body: JSON.stringify(rungPayload(row)),
          });
          mutated = true;
        }
      }
      await loadRungs(p.id);
      setRungMsg("Rungs saved.");
    } catch (e) {
      const message = e instanceof Error ? e.message : t("errorBody");
      if (mutated) await loadRungs(p.id).catch(() => undefined);
      setRungMsg(message);
    } finally {
      setRungBusy(false);
    }
  }

  async function restoreAttendance() {
    setRestoreMessage("");
    try {
      await api("/attendance/schedule/", { method: "POST", body: JSON.stringify({ action: "restore", profileId: Number(restoreProfileId), date: restoreDate, reason: restoreReason }) });
      setRestoreMessage("Attendance restored. No XP was backdated.");
      setRestoreReason("");
    } catch (error) { setRestoreMessage(error instanceof Error ? error.message : t("errorBody")); }
  }

  async function saveAttendanceOverride() {
    if (!attendanceTargetId) return;
    setAttendanceScheduleMessage("");
    try {
      await api("/attendance/schedule/", { method: "POST", body: JSON.stringify({ targetType: attendanceTargetType, targetId: Number(attendanceTargetId), days: attendanceTargetDays, override: attendanceOverride }) });
      setAttendanceScheduleMessage("Attendance schedule saved.");
      const refreshed = await api<any>("/attendance/schedule/");
      setAttendanceTargets(refreshed);
    } catch (error) { setAttendanceScheduleMessage(error instanceof Error ? error.message : t("errorBody")); }
  }

  async function save() {
    if (!p) return;
    setMsg("");
    try {
      const r = await api<any>("/admin/config/", {
        method: "POST",
        body: JSON.stringify({
          programmeId: p.id,
          name: p.name,
          location: p.location,
          target_xp: Number(p.target_xp),
          max_worker_points: Number(p.max_worker_points || 100),
          attendance_points: Number(p.attendance_points || 0),
          streak_rules: p.streak_rules || [],
          login_reward_config: p.login_reward_config || {},
          group_scoring_config: p.group_scoring_config || { minimum_group_size: 2, ranking_periods: ['weekly', 'monthly', 'overall'] },
          attendance_config: p.attendance_config || { default_days: [] },
          attendance_attention_days: Number(p.attendance_attention_days || 7),
          points_attention_days: Number(p.points_attention_days || 7),
          attention_grace_days: Number(p.attention_grace_days || 3),
          notification_retention_days: Number(
            p.notification_retention_days || 30,
          ),
          active: p.active !== false,
          status: p.status || (p.active === false ? "inactive" : "active"),
          public_enabled: p.public_enabled !== false,
          starts: date || null,
          milestones: p.milestones || [],
          public_map_token: p.public_map_token || "",
          public_map_token_expires_at: p.public_map_token_expires_at || null,
        }),
      });
      const x = Array.isArray(r.programmes) ? r.programmes[0] : null;
      if (x)
        setP({
          ...x,
          milestones: x.milestones || [],
          streak_rules: x.streak_rules || [],
          login_reward_config: x.login_reward_config || p.login_reward_config,
          group_scoring_config: x.group_scoring_config || p.group_scoring_config,
          attendance_config: x.attendance_config || p.attendance_config,
          public_config: x.public_config || {},
        });
      initialSnapshot.current = JSON.stringify({ ...x, starts: date || "" });
      setMsg(t("saved"));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : t("errorBody"));
    }
  }

  async function saveVisibility() {
    if (!p) return;
    setVisibilityMsg("");
    try {
      const r = await api<any>("/admin/config/", {
        method: "POST",
        body: JSON.stringify({
          programmeId: p.id,
          public_config: p.public_config || {},
          public_enabled: p.public_enabled !== false,
        }),
      });
      const x = Array.isArray(r.programmes) ? r.programmes[0] : null;
      if (x)
        setP((prev: typeof p) =>
          prev
            ? {
                ...prev,
                public_config: x.public_config || {},
                public_enabled: x.public_enabled !== false,
              }
            : prev,
        );
      setVisibilityMsg(t("publicSettingsSaved"));
    } catch (e) {
      setVisibilityMsg(e instanceof Error ? e.message : t("errorBody"));
    }
  }

  function addMilestone() {
    setP({
      ...p,
      milestones: [
        ...p.milestones,
        {
          tier: `milestone-${p.milestones.length + 1}`,
          xp: p.milestones.length
            ? Number(p.milestones.at(-1)?.xp || 0) + 100
            : 100,
          color: STATIC_COLORS.milestone,
          rewardId: "",
          bonusXp: 0,
        },
      ],
    });
  }

  function addStreak() {
    const last = p.streak_rules.at(-1);
    setP({
      ...p,
      streak_rules: [
        ...p.streak_rules,
        { events: last ? Number(last.events ?? last.days) + 1 : 3, multiplier: 1.3 },
      ],
    });
  }
  const query = configSearch.trim().toLowerCase();
  const matchesConfig = (value: string) =>
    !query || value.toLowerCase().includes(query);

  const isDirty = Boolean(
    p &&
    initialSnapshot.current &&
    JSON.stringify({ ...p, starts: date || "" }) !== initialSnapshot.current,
  );
  useEffect(() => {
    const guard = (event: BeforeUnloadEvent) => {
      if (isDirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [isDirty]);

  const visibleDefaults = useMemo(
    () => ({
      programme: true,
      location: true,
      collectiveXp: true,
      targetXp: true,
      participants: true,
      groups: true,
      highRisers: true,
      skillsCompleted: true,
      challengesCompleted: true,
      attendance: true,
      challengeProgress: true,
      event: true,
    }),
    [],
  );
  const visibilityLabels: Record<string, { label: string; help: string }> = {
    programme: {
      label: t("public_programme"),
      help: t("public_programme_help"),
    },
    location: { label: t("public_location"), help: t("public_location_help") },
    collectiveXp: {
      label: t("public_collectiveXp"),
      help: t("public_collectiveXp_help"),
    },
    targetXp: { label: t("public_targetXp"), help: t("public_targetXp_help") },
    participants: {
      label: t("public_participants"),
      help: t("public_participants_help"),
    },
    groups: { label: t("public_groups"), help: t("public_groups_help") },
    highRisers: {
      label: t("public_highRisers"),
      help: t("public_highRisers_help"),
    },
    skillsCompleted: {
      label: t("public_skillsCompleted"),
      help: t("public_skillsCompleted_help"),
    },
    challengesCompleted: {
      label: t("public_challengesCompleted"),
      help: t("public_challengesCompleted_help"),
    },
    attendance: {
      label: "Attendance",
      help: "Show today’s attendance against registered participants on the public board.",
    },
    challengeProgress: {
      label: "Challenge progress",
      help: "Show total, active and completed challenges on the public board.",
    },
    event: { label: t("public_event"), help: t("public_event_help") },
  };
  if (!p && loadError)
    return (
      <div className="page">
        <Card>
          <div className="section-head">
            <div>
              <h3>{t("errorTitle")}</h3>
              <p className="muted">{loadError}</p>
            </div>
            <Button
              icon={RefreshCw}
              onClick={() => {
                setLoadError("");
                loadConfig().catch((e) =>
                  setLoadError(e instanceof Error ? e.message : t("errorBody")),
                );
              }}
            >
              {t("tryAgain")}
            </Button>
          </div>
        </Card>
      </div>
    );
  if (!p)
    return (
      <div className="page">
        <div className="page-title">
          <div>
            <span className="eyebrow">{t("programmeControl").toUpperCase()}</span>
            <h2>{t("programmeControl")}</h2>
          </div>
          <Target size={34} />
        </div>
        <ConfigSkeleton />
      </div>
    );

  return (
    <div className="page">
      <div className="page-title">
        <div>
          <span className="eyebrow">{t("programmeControl").toUpperCase()}</span>
          <h2>{t("programmeControl")}</h2>
          <p>{t("configHelp")}</p>
        </div>
        <Target size={34} />
      </div>
      <Card className="config-search-card">
        <label className="config-search">
          <span className="sr-only">{t("searchConfiguration")}</span>
          <input
            value={configSearch}
            onChange={(e) => setConfigSearch(e.target.value)}
            placeholder={t("searchConfiguration")}
            aria-label={t("searchConfiguration")}
          />
        </label>
      </Card>

      <div className="grid-2">
        <CollapsibleCard
          className={
            matchesConfig("programme attendance general xp")
              ? ""
              : "config-search-hidden"
          }
          title={t("programmeAttendance")}
          description={t("programmeAttendanceHelp")}
          icon={Flame}
        >
          <label>
            {t("programmeName")}
            <input
              maxLength={120}
              value={p.name || ""}
              onChange={(e) => setP({ ...p, name: e.target.value })}
            />
          </label>
          <label>
            {t("location")}
            <input
              maxLength={120}
              value={p.location || ""}
              onChange={(e) => setP({ ...p, location: e.target.value })}
            />
          </label>
          <label>
            {t("targetXp")}
            <input
              type="number"
              min="1"
              max="100000000"
              value={
                p.target_xp === undefined ? "" : String(Number(p.target_xp))
              }
              onChange={(e) =>
                setP({ ...p, target_xp: cleanNumber(e.target.value) })
              }
            />
          </label>
          <label>
            {t("maxWorkerAward")}
            <input
              type="number"
              min="1"
              max="5000"
              value={
                p.max_worker_points === undefined
                  ? ""
                  : String(Number(p.max_worker_points))
              }
              onChange={(e) =>
                setP({ ...p, max_worker_points: cleanNumber(e.target.value) })
              }
            />
          </label>
          <label>
            QR onsite attendance base XP
            <input
              type="number"
              min="0"
              max="5000"
              value={
                p.attendance_points === undefined
                  ? ""
                  : String(Number(p.attendance_points))
              }
              onChange={(e) =>
                setP({ ...p, attendance_points: cleanNumber(e.target.value) })
              }
            />
          </label>
          <div className="attendance-days-config">
            <div>
              <strong>Default attendance days</strong>
              <p className="muted">These days apply to everyone unless a group or individual has an override.</p>
            </div>
            <div className="weekday-checkboxes">
              {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((day, index) => {
                const selected = (p.attendance_config?.default_days || []).includes(index);
                return <label className="weekday-option" key={day}>
                  <input type="checkbox" checked={selected} onChange={(e) => {
                    const current = p.attendance_config?.default_days || [];
                    const next = e.target.checked ? [...current, index] : current.filter((value: number) => value !== index);
                    setP({ ...p, attendance_config: { ...(p.attendance_config || {}), default_days: next.sort((a: number, b: number) => a - b) } });
                  }} />
                  <span>{day}</span>
                </label>;
              })}
            </div>
          </div>
          <div className="attendance-days-config">
            <strong>Group and individual schedules</strong>
            <p className="muted">Set a custom schedule for a group or a young person. Clear the override to inherit the programme or group schedule.</p>
            <div className="grid-2">
              <label>Assignment type
                <select value={attendanceTargetType} onChange={(e) => { setAttendanceTargetType(e.target.value as "group" | "person"); setAttendanceTargetId(""); setAttendanceTargetDays([]); }}>
                  <option value="group">Group</option><option value="person">Young person</option>
                </select>
              </label>
              <label>{attendanceTargetType === "group" ? "Group" : "Young person"}
                <select value={attendanceTargetId} onChange={(e) => {
                  const id = e.target.value; setAttendanceTargetId(id);
                  const rows = attendanceTargetType === "group" ? attendanceTargets?.groups : attendanceTargets?.people;
                  const found = (rows || []).find((row: any) => String(row.id) === id);
                  setAttendanceTargetDays(
                    Array.isArray(found?.attendanceDays)
                      ? found.attendanceDays
                      : (Array.isArray(found?.effectiveDays) ? found.effectiveDays : []),
                  );
                  setAttendanceOverride(found?.attendanceDays !== null);
                }}>
                  <option value="">Choose…</option>
                  {(attendanceTargetType === "group" ? (attendanceTargets?.groups || []) : (attendanceTargets?.people || [])).map((row: any) => <option key={row.id} value={row.id}>{row.name || row.gamertag}{row.isActive === false ? " (account disabled)" : ""}{Array.isArray(row.groups) && row.groups.length ? ` · ${row.groups.join(", ")}` : ""}</option>)}
                </select>
              </label>
            </div>
            <label className="weekday-option"><input type="checkbox" checked={attendanceOverride} onChange={(e) => {
              if (e.target.checked && !attendanceOverride && attendanceTargetId) {
                const rows = attendanceTargetType === "group" ? attendanceTargets?.groups : attendanceTargets?.people;
                const found = (rows || []).find((row: any) => String(row.id) === attendanceTargetId);
                setAttendanceTargetDays(Array.isArray(found?.effectiveDays) ? found.effectiveDays : []);
              }
              setAttendanceOverride(e.target.checked);
            }} /> Use custom schedule (otherwise inherit)</label>
            {attendanceOverride && <div className="weekday-checkboxes">
              {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((day, index) => <label className="weekday-option" key={day}><input type="checkbox" checked={attendanceTargetDays.includes(index)} onChange={(e) => setAttendanceTargetDays(current => e.target.checked ? [...current, index].sort() : current.filter(value => value !== index))} /><span>{day}</span></label>)}
            </div>}
            <div className="attendance-restore-panel">
              <strong>Restore a missed attendance record</strong>
              <p className="muted">For genuine scanning or recording problems. This updates the streak but never awards historical XP.</p>
              <div className="grid-2">
                <label>Young person
                  <select value={restoreProfileId} onChange={(e) => setRestoreProfileId(e.target.value)}><option value="">Choose…</option>{(attendanceTargets?.people || []).map((person: any) => <option key={person.id} value={person.id}>{person.gamertag}</option>)}</select>
                </label>
                <label>Attendance date<input type="date" value={restoreDate} onChange={(e) => setRestoreDate(e.target.value)} /></label>
              </div>
              <label>Reason<textarea value={restoreReason} onChange={(e) => setRestoreReason(e.target.value)} minLength={8} maxLength={240} rows={2} placeholder="Explain why the attendance record needs correcting" /></label>
              <Button variant="secondary" onClick={restoreAttendance} disabled={!restoreProfileId || !restoreDate || restoreReason.trim().length < 8}>Restore attendance</Button>
              {restoreMessage && <p className="muted" role="status">{restoreMessage}</p>}
            </div>
            <Button onClick={saveAttendanceOverride} disabled={!attendanceTargetId}>Save assignment schedule</Button>
            {attendanceScheduleMessage && <p className="muted" role="status">{attendanceScheduleMessage}</p>}
          </div>
          <div className="grid-2">
            <label>
              {t("attendanceAttentionDays")}
              <input
                type="number"
                min="1"
                max="365"
                value={p.attendance_attention_days || 7}
                onChange={(e) =>
                  setP({
                    ...p,
                    attendance_attention_days:
                      cleanNumber(e.target.value) || "1",
                  })
                }
              />
            </label>
            <label>
              {t("pointsAttentionDays")}
              <input
                type="number"
                min="1"
                max="365"
                value={p.points_attention_days || 7}
                onChange={(e) =>
                  setP({
                    ...p,
                    points_attention_days: cleanNumber(e.target.value) || "1",
                  })
                }
              />
            </label>
          </div>
          <label>
            {t("gracePeriodDays")}
            <input
              type="number"
              min="1"
              max="365"
              value={p.attention_grace_days || 3}
              onChange={(e) =>
                setP({
                  ...p,
                  attention_grace_days: cleanNumber(e.target.value) || "1",
                })
              }
            />
          </label>
          <CalendarField
            label={t("programmeDate")}
            value={date}
            onChange={setDate}
            withTime={false}
          />
          <label>
            {t("notificationRetention")}
            <input
              type="number"
              min="1"
              max="365"
              value={p.notification_retention_days || 30}
              onChange={(e) =>
                setP({
                  ...p,
                  notification_retention_days: Math.max(
                    1,
                    Math.min(365, Number(e.target.value) || 1),
                  ),
                })
              }
            />
          </label>
          <div className="config-save-row">
            <Button icon={Save} onClick={() => setConfirm({ kind: "save" })}>
              {t("saveChanges")}
            </Button>
            {msg && <span className="muted">{msg}</span>}
          </div>
        </CollapsibleCard>

        <CollapsibleCard
          className={
            matchesConfig("attendance streak rewards")
              ? ""
              : "config-search-hidden"
          }
          title="QR onsite attendance rewards"
          description="A youth worker displays a short-lived attendance QR. Only assigned attendance days count towards a streak, and one successful scan per young person per programme-local day earns base XP multiplied by the streak reward."
          summary={`${p.streak_rules.length} ${t("rules").toLowerCase()}`}
          icon={Flame}
        >
          <div className="section-head">
            <div>
              <h3>{t("streakRules")}</h3>
              <p className="muted">{t("highestMatchingRule")}</p>
            </div>
            <Button variant="secondary" icon={Plus} onClick={addStreak}>
              {t("addRule")}
            </Button>
          </div>
          {p.streak_rules.map((r: any, i: number) => (
            <div className="milestone-editor" key={`${r.events ?? r.days}-${i}`}>
              <label>
                {t("consecutiveDays")}
                <input
                  type="number"
                  min="1"
                  max="365"
                  value={r.events ?? r.days ?? 1}
                  onChange={(e) =>
                    setP({
                      ...p,
                      streak_rules: p.streak_rules.map((x: any, j: number) =>
                        j === i ? { ...x, events: Number(e.target.value) } : x,
                      ),
                    })
                  }
                />
              </label>
              <label>
                {t("multiplier")}
                <input
                  type="number"
                  min="1"
                  max="10"
                  step="0.1"
                  value={r.multiplier}
                  onChange={(e) =>
                    setP({
                      ...p,
                      streak_rules: p.streak_rules.map((x: any, j: number) =>
                        j === i
                          ? { ...x, multiplier: Number(e.target.value) }
                          : x,
                      ),
                    })
                  }
                />
              </label>
              <Button
                variant="ghost"
                icon={Trash2}
                aria-label={t("removeRule")}
                onClick={() => setConfirm({ kind: "removeStreak", id: i })}
              />
            </div>
          ))}
          {!p.streak_rules.length && (
            <div className="empty-state">
              <Flame />
              <strong>{t("noStreakBonus")}</strong>
              <span>{t("baseAttendanceStillApplies")}</span>
            </div>
          )}
          <div className="config-save-row">
            <Button icon={Save} onClick={() => setConfirm({ kind: "save" })}>
              {t("saveChanges")}
            </Button>
          </div>
        </CollapsibleCard>

        <CollapsibleCard
          className={matchesConfig("daily login streak rewards") ? "" : "config-search-hidden"}
          title="Daily login rewards"
          description="Reward young people for signing in on consecutive programme-local days."
          summary={`${p.login_reward_config?.daily_xp ?? 10} XP daily · ${(p.login_reward_config?.milestones || []).length} milestones`}
          icon={Flame}
        >
          <Toggle
            checked={p.login_reward_config?.enabled !== false}
            onChange={(enabled) => setP({...p, login_reward_config: {...p.login_reward_config, enabled}})}
            label="Enable daily login rewards"
            description="Only successful young-person logins count. Refreshing a session does not count."
          />
          <div className="milestone-editor">
            <label>Daily login XP<input type="number" min="0" max="5000" value={p.login_reward_config?.daily_xp ?? 10} onChange={(e) => setP({...p, login_reward_config: {...p.login_reward_config, daily_xp: Number(e.target.value)}})} /></label>
            <label>Timezone<input value={p.login_reward_config?.timezone || "Europe/London"} onChange={(e) => setP({...p, login_reward_config: {...p.login_reward_config, timezone: e.target.value}})} placeholder="Europe/London" /></label>
          </div>
          <div className="section-head"><div><h3>Streak milestone bonuses</h3><p className="muted">Additional XP is awarded once when each threshold is reached in a streak cycle.</p></div><Button variant="secondary" icon={Plus} onClick={() => { const rules=p.login_reward_config?.milestones || []; const last=rules.at(-1); setP({...p, login_reward_config:{...p.login_reward_config, milestones:[...rules,{days:last ? Number(last.days)+1 : 2, bonus_xp:25}]}}); }}>Add milestone</Button></div>
          {(p.login_reward_config?.milestones || []).map((rule: any, i: number) => <div className="milestone-editor" key={`login-${i}`}>
            <label>Consecutive days<input type="number" min="1" max="365" value={rule.days} onChange={(e) => setP({...p, login_reward_config:{...p.login_reward_config, milestones:p.login_reward_config.milestones.map((x:any,j:number)=>j===i?{...x,days:Number(e.target.value)}:x)}})} /></label>
            <label>Bonus XP<input type="number" min="0" max="50000" value={rule.bonus_xp} onChange={(e) => setP({...p, login_reward_config:{...p.login_reward_config, milestones:p.login_reward_config.milestones.map((x:any,j:number)=>j===i?{...x,bonus_xp:Number(e.target.value)}:x)}})} /></label>
            <Button variant="ghost" icon={Trash2} aria-label="Remove login milestone" onClick={() => setP({...p, login_reward_config:{...p.login_reward_config, milestones:p.login_reward_config.milestones.filter((_:any,j:number)=>j!==i)}})} />
          </div>)}
          <div className="config-save-row"><Button icon={Save} onClick={() => setConfirm({kind:"save"})}>{t("saveChanges")}</Button></div>
        </CollapsibleCard>

        <CollapsibleCard
          className={matchesConfig("group scoring fairness leaderboard") ? "" : "config-search-hidden"}
          title="Group scoring fairness"
          description="Groups keep their collective XP total, while competitive ranking uses average XP per eligible member so larger groups do not win simply because they have more people."
          summary={`Minimum ${p.group_scoring_config?.minimum_group_size ?? 2} eligible members`}
          icon={Users}
        >
          <label>
            Minimum eligible members to appear in the group leaderboard
            <input
              type="number"
              min="1"
              max="100"
              value={p.group_scoring_config?.minimum_group_size ?? 2}
              onChange={(e) => setP({
                ...p,
                group_scoring_config: {
                  ...p.group_scoring_config,
                  minimum_group_size: Math.max(1, Math.min(100, Number(e.target.value) || 1)),
                },
              })}
            />
          </label>
          <p className="muted">Youth workers can choose for each group whether inactive accounts count towards its average. Departed or transferred members are excluded from future scoring, while XP already earned for the original group remains there.</p>
          <div className="config-save-row">
            <Button icon={Save} onClick={() => setConfirm({ kind: "save" })}>
              {t("saveChanges")}
            </Button>
          </div>
        </CollapsibleCard>

        <CollapsibleCard
          className={
            matchesConfig("milestones avatar progression")
              ? ""
              : "config-search-hidden"
          }
          title={t("milestones")}
          description={t("milestonesHelp")}
          summary={`${p.milestones.length} ${t("levels").toLowerCase()}`}
          icon={Target}
        >
          <div className="section-head">
            <div>
              <h3>{t("milestoneLevels")}</h3>
              <p className="muted">{t("milestoneValidationHelp")}</p>
            </div>
            <Button variant="secondary" icon={Plus} onClick={addMilestone}>
              {t("addMilestone")}
            </Button>
          </div>
          {p.milestones.map((m: any, i: number) => (
            <div className="milestone-editor programme-milestone-editor" key={i}>
              <label>
                {t("tierName")}
                <input
                  maxLength={60}
                  value={m.tier || ""}
                  onChange={(e) =>
                    setP({
                      ...p,
                      milestones: p.milestones.map((x: any, j: number) =>
                        j === i ? { ...x, tier: e.target.value } : x,
                      ),
                    })
                  }
                />
              </label>
              <label>
                {t("milestoneColour")}
                <input
                  type="color"
                  value={m.color || STATIC_COLORS.milestone}
                  onChange={(e) =>
                    setP({
                      ...p,
                      milestones: p.milestones.map((x: any, j: number) =>
                        j === i ? { ...x, color: e.target.value } : x,
                      ),
                    })
                  }
                />
              </label>
              <label>
                {t("xpThreshold")}
                <input
                  type="number"
                  min="0"
                  max="100000000"
                  value={m.xp ?? 0}
                  onChange={(e) =>
                    setP({
                      ...p,
                      milestones: p.milestones.map((x: any, j: number) =>
                        j === i ? { ...x, xp: Number(e.target.value) || 0 } : x,
                      ),
                    })
                  }
                />
              </label>
              <label>
                Scratch card (optional)
                <select
                  value={m.rewardId ?? ""}
                  onChange={(e) =>
                    setP({
                      ...p,
                      milestones: p.milestones.map((x: any, j: number) =>
                        j === i
                          ? {
                              ...x,
                              rewardId: e.target.value
                                ? Number(e.target.value)
                                : "",
                            }
                          : x,
                      ),
                    })
                  }
                >
                  <option value="">No scratch card</option>
                  {(p.rewards || []).map((r: any) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Bonus XP (optional)
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={m.bonusXp ?? 0}
                  onChange={(e) =>
                    setP((prev: any) => ({
                      ...prev,
                      milestones: prev.milestones.map((x: any, j: number) =>
                        j === i ? { ...x, bonusXp: e.target.value === "" ? 0 : Number(e.target.value) } : x,
                      ),
                    }))
                  }
                />
              </label>
              <Button
                variant="ghost"
                icon={Trash2}
                aria-label={t("removeMilestone")}
                onClick={() => setConfirm({ kind: "removeMilestone", id: i })}
              />
            </div>
          ))}
          <div className="config-save-row">
            <Button icon={Save} onClick={() => setConfirm({ kind: "save" })}>
              {t("saveChanges")}
            </Button>
          </div>
              <div className="section-head" style={{ marginTop: 24 }}>
                <div>
                  <h3>Level rungs</h3>
                  <p className="muted">
                    Add checkpoints between milestones on the individual track.
                    Rungs unlock automatically when a young person reaches their
                    XP threshold.
                  </p>
                </div>
                <Button variant="secondary" icon={Plus} onClick={addRungRow}>
                  Add rung
                </Button>
              </div>
              {rungMsg && (
                <p className="muted" role="status">{rungMsg}</p>
              )}
              {rungs.length === 0 ? (
                <p className="muted">No level rungs configured yet.</p>
              ) : (
                rungs.map((rung: any) => {
                  const key = rung.id ?? rung._tempId;
                  return (
                    <div
                      className="milestone-editor programme-milestone-editor"
                      key={key}
                    >
                      <label>
                        Rung name
                        <input
                          type="text"
                          maxLength={120}
                          value={rung.name || ""}
                          onChange={(e) =>
                            updateRungRow(key, { name: e.target.value })
                          }
                        />
                      </label>
                      <label>
                        XP threshold
                        <input
                          type="number"
                          min="1"
                          max="100000000"
                          value={rung.xp ?? ""}
                          onChange={(e) =>
                            updateRungRow(key, {
                              xp:
                                e.target.value === ""
                                  ? ""
                                  : Number(e.target.value),
                            })
                          }
                        />
                      </label>
                      <label>
                        Bonus XP
                        <input
                          type="number"
                          min="0"
                          max="100000"
                          value={rung.bonusXp ?? 0}
                          onChange={(e) =>
                            updateRungRow(key, {
                              bonusXp:
                                e.target.value === ""
                                  ? 0
                                  : Number(e.target.value),
                            })
                          }
                        />
                      </label>
                      <label>
                        Reward
                        <select
                          value={rung.rewardId ?? ""}
                          onChange={(e) =>
                            updateRungRow(key, {
                              rewardId: e.target.value
                                ? Number(e.target.value)
                                : null,
                            })
                          }
                        >
                          <option value="">No reward</option>
                          {(p.rewards || []).map((reward: any) => (
                            <option key={reward.id} value={reward.id}>
                              {reward.name || "Unnamed reward"}
                            </option>
                          ))}
                        </select>
                      </label>
                      <Toggle
                        checked={rung.active !== false}
                        onChange={(enabled) =>
                          updateRungRow(key, { active: enabled })
                        }
                        label={rung.active === false ? "Inactive" : "Active"}
                      />
                      <Button
                        variant="ghost"
                        icon={Trash2}
                        disabled={rungBusy}
                        onClick={() => removeRungRow(rung)}
                        aria-label="Remove rung"
                      />
                    </div>
                  );
                })
              )}
              <div className="config-save-row">
                <Button icon={Save} disabled={rungBusy} onClick={saveRungs}>
                  Save rungs
                </Button>
              </div>
        </CollapsibleCard>

        <CollapsibleCard
          className={
            matchesConfig("public dashboard visibility")
              ? ""
              : "config-search-hidden"
          }
          title={t("publicDashboardVisibility")}
          description={t("publicVisibilityHelp")}
          icon={Eye}
        >
          <Toggle
            label={t("publicDashboardEnabled")}
            description={t("publicDashboardEnabledHelp")}
            checked={p.public_enabled !== false}
            onChange={(v) => setP({ ...p, public_enabled: v })}
          />
          <div className="visibility-grid">
            {Object.entries(visibleDefaults).map(([k, defaultValue]) => (
              <Toggle
                key={k}
                label={visibilityLabels[k].label}
                description={visibilityLabels[k].help}
                checked={Boolean(p.public_config?.[k] ?? defaultValue)}
                onChange={(v) =>
                  setP({
                    ...p,
                    public_config: { ...(p.public_config || {}), [k]: v },
                  })
                }
              />
            ))}
          </div>
          <div className="config-save-row">
            <Button
              icon={Save}
              onClick={() => setConfirm({ kind: "visibility" })}
            >
              {t("savePublicVisibility")}
            </Button>
            {visibilityMsg && (
              <span
                className={
                  visibilityMsg === t("publicSettingsSaved")
                    ? "success"
                    : "field-error"
                }
              >
                {visibilityMsg}
              </span>
            )}
          </div>
        </CollapsibleCard>
      </div>

      <div className="config-link-grid">
        <Link
          className={
            matchesConfig("notification audio sounds")
              ? "config-link-card"
              : "config-link-card config-search-hidden"
          }
          to="/admin/notification-sounds"
        >
          <Bell />
          <span>
            <strong>Notification sounds</strong>
            <small>
              Upload positive, negative, bravo and motivation sounds
            </small>
          </span>
        </Link>
      </div>

      <ConfirmDialog
        open={confirm?.kind === "save"}
        title={t("confirmSaveConfiguration")}
        body={t("confirmSaveConfigurationBody")}
        confirmLabel={t("saveChanges")}
        onConfirm={async () => {
          setConfirm(null);
          await save();
        }}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm?.kind === "visibility"}
        title={t("confirmSaveConfiguration")}
        body={t("confirmSaveConfigurationBody")}
        confirmLabel={t("saveChanges")}
        onConfirm={async () => {
          setConfirm(null);
          await saveVisibility();
        }}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm?.kind === "removeStreak"}
        title={t("removeRule")}
        body={t("confirmRemoveConfiguration")}
        confirmLabel={t("remove")}
        danger
        onConfirm={() => {
          const i = Number(confirm?.id);
          setP((prev: any) => ({
            ...prev,
            streak_rules: prev.streak_rules.filter(
              (_: any, j: number) => j !== i,
            ),
          }));
          setConfirm(null);
        }}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm?.kind === "removeMilestone"}
        title={t("removeMilestone")}
        body={t("confirmRemoveConfiguration")}
        confirmLabel={t("remove")}
        danger
        onConfirm={() => {
          const i = Number(confirm?.id);
          setP((prev: any) => ({
            ...prev,
            milestones: prev.milestones.filter((_: any, j: number) => j !== i),
          }));
          setConfirm(null);
        }}
        onCancel={() => setConfirm(null)}
      />
      {isDirty && (
        <div className="unsaved-bar" role="status">
          <span>{t("unsavedChanges")}</span>
          <Button variant="secondary" onClick={() => loadConfig()}>
            {t("discardChanges")}
          </Button>
          <Button onClick={() => setConfirm({ kind: "save" })}>
            {t("saveChanges")}
          </Button>
        </div>
      )}
      <Toast
        message={msg}
        tone={msg === t("saved") ? "success" : "info"}
        onDismiss={() => setMsg("")}
      />
    </div>
  );
}
