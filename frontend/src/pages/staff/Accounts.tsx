import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { Button, Card, ConfirmDialog, Pill } from "../../components/ui";
import {
  UserPlus,
  Users,
  Search,
  ShieldCheck,
  ShieldOff,
  Trash2,
  Eye,
  EyeOff,
} from "lucide-react";
import { avatarOptions } from "../../components/AvatarPicker";
import { avatarAsset } from "../../components/QuestArt";
import { useToast } from "../../components/ToastProvider";
import { t } from "../../i18n";

type Account = {
  userId: number;
  profileId: number;
  username: string;
  gamertag: string;
  role: string;
  avatar?: string;
  isActive: boolean;
  programmeId?: number | null;
  programmeName?: string | null;
  programmes?: Array<{ id: number; name: string; status?: string }>;
  canEdit?: boolean;
};
const roleLabel = (role: string) =>
  role === "youth" ? "Player" : role === "worker" ? "Youth worker" : "Admin";

export function Accounts({ role }: { role: "worker" | "admin" }) {
  const [items, setItems] = useState<Account[]>([]),
    [query, setQuery] = useState(""),
    [tab, setTab] = useState(role === "admin" ? "youth" : "youth"),
    [meta, setMeta] = useState<any>({
      total: 0,
      page: 1,
      limit: 40,
      hasMore: false,
    });
  const [f, setF] = useState({
    username: "",
    password: "",
    gamertag: "",
    role: "youth",
    avatar: "alex",
  });
  const [confirm, setConfirm] = useState<any>(null);
  const [programmes, setProgrammes] = useState<any[]>([]);
  const [createProgrammeIds, setCreateProgrammeIds] = useState<number[]>([]);
  const [showCreatePassword, setShowCreatePassword] = useState(false);
  const [history, setHistory] = useState<Record<number, any>>({});
  const [membershipDrafts, setMembershipDrafts] = useState<Record<number, number[]>>({});
  const [historyBusy, setHistoryBusy] = useState<number | null>(null);
  const { show } = useToast();
  const load = () =>
    api<any>(
      `/staff/accounts/?role=${encodeURIComponent(tab)}&q=${encodeURIComponent(query)}&page=1&limit=40`,
    )
      .then((r) => {
        setItems(
          (r.items || []).filter(
            (x: any) =>
              !String(x.username || "").startsWith("deleted_") &&
              x.gamertag !== "Deleted account",
          ),
        );
        setMeta(r);
        setMembershipDrafts(Object.fromEntries((r.items || []).map((x: any) => [x.userId, (x.programmes || []).filter((p: any) => p.status === "active").map((p: any) => Number(p.id))])));
      })
      .catch((e) =>
        show(
          e instanceof Error ? e.message : "Unable to load accounts",
          "error",
        ),
      );
  useEffect(() => {
    const id = window.setTimeout(load, 180);
    return () => window.clearTimeout(id);
  }, [tab, query]);
  useEffect(() => {
    if (role !== "admin") return;
    api<any>("/admin/instances/").then((r) => { setProgrammes(r.items || []); setCreateProgrammeIds(r.currentId ? [Number(r.currentId)] : []); }).catch(() => setProgrammes([]));
  }, [role]);
  const tabs =
    role === "admin"
      ? [
          ["youth", "Player"],
          ["worker", "Youth worker"],
          ["admin", "Admin"],
        ]
      : [["youth", "Player"]];
  const filtered = useMemo(
    () => items.filter((x) => x.role === tab),
    [items, tab],
  );
  async function create() {
    try {
      await api("/staff/accounts/", {
        method: "POST",
        body: JSON.stringify({ ...f, role: tab, programmeIds: role === "admin" ? createProgrammeIds : undefined }),
      });
      setF({ ...f, username: "", password: "", gamertag: "", avatar: "alex" });
      show(`${roleLabel(tab)} account created`, "success");
      await load();
    } catch (e) {
      show(
        e instanceof Error ? e.message : "Unable to create account",
        "error",
      );
    }
  }
  async function accountAction(body: any, message: string) {
    try {
      await api("/staff/accounts/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      show(message, "success");
      if (["archive_membership", "restore_membership", "set_memberships", "reassign_programme"].includes(body.action)) {
        window.dispatchEvent(new CustomEvent("yq-programme-memberships-changed"));
      }
      await load();
    } catch (e) {
      show(
        e instanceof Error ? e.message : "Unable to update account",
        "error",
      );
    }
  }
  return (
    <div className="page">
      <div className="page-title">
        <div>
          <span className="eyebrow">{t("accountsEyebrow")}</span>
          <h2>{t("manageAccounts")}</h2>
          <p>{t("accountsHelpDetailed")}</p>
        </div>
        <Users size={34} />
      </div>
      <div className="segmented-tabs account-role-tabs">
        {tabs.map(([k, l]) => (
          <button
            key={k}
            className={tab === k ? "active" : ""}
            onClick={() => {
              setTab(k);
              setF({ ...f, role: k });
            }}
          >
            {l}
          </button>
        ))}
      </div>
      <div className="grid-2">
        <Card className="account-create-card">
          <h3>Create {roleLabel(tab).toLowerCase()}</h3>
          <label>
            {t("username")}
            <input
              value={f.username}
              onChange={(e) => setF({ ...f, username: e.target.value })}
            />
          </label>
          <label>
            {t("gamertag")}
            <input
              value={f.gamertag}
              onChange={(e) => setF({ ...f, gamertag: e.target.value })}
            />
          </label>
          <label>
            {t("password")}
            <div className="password-input-wrap">
              <input type={showCreatePassword ? "text" : "password"} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
              <button type="button" className="password-visibility" aria-label={showCreatePassword ? "Hide password" : "Show password"} onClick={() => setShowCreatePassword(v => !v)}>{showCreatePassword ? <EyeOff size={18} /> : <Eye size={18} />}</button>
            </div>
          </label>
          {role === "admin" && (
            <fieldset className="account-programme-selection">
              <legend>Programme membership</legend>
              <small className="muted">Select every programme this account should belong to. At least one is required.</small>
              {programmes.filter((programme) => programme.active && programme.status === "active").map((programme) => (
                <label key={programme.id}>
                  <input type="checkbox" checked={createProgrammeIds.includes(Number(programme.id))} onChange={(e) => setCreateProgrammeIds((current) => e.target.checked ? [...current, Number(programme.id)] : current.filter((id) => id !== Number(programme.id)))} />
                  {programme.name}
                </label>
              ))}
            </fieldset>
          )}
          {tab === "youth" && (
            <div>
              <span className="eyebrow">{t("profilePicture")}</span>
              <div className="account-create-avatar">
                <img src={avatarAsset(f.avatar)} alt="" />
                <select
                  value={f.avatar}
                  onChange={(e) => setF({ ...f, avatar: e.target.value })}
                >
                  {avatarOptions.map((a, i) => (
                    <option key={a} value={a}>
                      Avatar {String(i + 1).padStart(2, "0")}
                    </option>
                  ))}
                </select>
              </div>
              <small className="muted">{t("playerCanChangeLater")}</small>
            </div>
          )}
          <Button icon={UserPlus} onClick={create}>
            {t("createAccount")}
          </Button>
        </Card>
        <Card>
          <div className="section-head">
            <div>
              <h3>{roleLabel(tab)} accounts</h3>
              <p className="muted">
                {meta.total || filtered.length} accounts ·{" "}
                {filtered.filter((x) => x.isActive).length} active on this page
              </p>
            </div>
          </div>
          <div className="account-search">
            <Search size={16} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("searchAccounts")}
            />
          </div>
          <div className="activity-list account-list">
            {!filtered.length && query.trim() && (
              <div className="account-search-empty">
                <Search size={24} />
                <strong>{t("noMatchingAccounts")}</strong>
                <span>{t("tryAccountSearch")}</span>
              </div>
            )}
            {filtered.map((x) => (
              <details
                className={`account-card ${x.isActive ? "" : "is-disabled"}`}
                key={x.userId}
              >
                <summary className="account-card-summary">
                  <div className="account-card-identity">
                    <span className="account-avatar">
                      {x.gamertag?.slice(0, 1)?.toUpperCase() || "?"}
                    </span>
                    <span>
                      <strong>{x.gamertag}</strong>
                      <small>{x.username}</small>
                    </span>
                  </div>
                  <Pill>{x.isActive ? "Active" : "Access revoked"}</Pill>
                  <span className="account-card-chevron" aria-hidden="true">
                    ⌄
                  </span>
                </summary>
                <div className="account-card-body">
                  <div className="account-card-meta">
                    <span>
                      <b>Role</b>
                      {roleLabel(x.role)}
                    </span>
                    <span>
                      <b>Status</b>
                      {x.isActive ? "Sign-in enabled" : "Sign-in disabled"}
                    </span>
                  </div>
                  {role === "admin" && x.role !== "admin" && <fieldset className="account-programme-selection account-existing-memberships">
                    <legend>Manage programme access</legend>
                    {programmes.filter((programme) => programme.active && programme.status === "active").map((programme) => {
                      const selectedIds = membershipDrafts[x.userId] ?? (x.programmes || []).filter((item) => item.status === "active").map((item) => Number(item.id));
                      return <label key={programme.id}>
                        <input type="checkbox" checked={selectedIds.includes(Number(programme.id))} onChange={(event) => setMembershipDrafts((current) => ({ ...current, [x.userId]: event.target.checked ? [...selectedIds, Number(programme.id)] : selectedIds.filter((id) => id !== Number(programme.id)) }))} />
                        {programme.name}
                      </label>;
                    })}
                    <Button variant="secondary" disabled={!(membershipDrafts[x.userId] ?? (x.programmes || []).filter((item) => item.status === "active").map((item) => Number(item.id))).length} onClick={() => void accountAction({ action: "set_memberships", userId: x.userId, programmeIds: membershipDrafts[x.userId] ?? (x.programmes || []).filter((item) => item.status === "active").map((item) => Number(item.id)) }, `${x.gamertag} programme memberships updated`)}>Save memberships</Button>
                  </fieldset>}
                  <div className="account-programme-memberships">
                    <b>Programme memberships</b>
                    {(x.programmes || []).length ? (x.programmes || []).map((programme) => <div className="account-programme-membership" key={programme.id}>
                      <span>{programme.name} · {programme.status}</span>
                      {role === "admin" && <Button variant="ghost" disabled={programme.id === x.programmeId && programme.status === "active"} onClick={() => void accountAction({ action: programme.status === "active" ? "archive_membership" : "restore_membership", userId: x.userId, programmeId: programme.id }, `${programme.name} membership ${programme.status === "active" ? "archived" : "restored"}`)}>{programme.status === "active" ? "Archive" : "Restore"}</Button>}
                    </div>) : <span>No programme memberships</span>}
                  </div>
                  <div className="account-history-control">
                    <Button variant="secondary" disabled={historyBusy === x.profileId} onClick={async () => {
                      if (history[x.profileId]) { setHistory((current) => { const next = { ...current }; delete next[x.profileId]; return next; }); return; }
                      setHistoryBusy(x.profileId);
                      try { const result = await api<any>(`/worker/participant-history/?profileId=${x.profileId}`); setHistory((current) => ({ ...current, [x.profileId]: result })); }
                      catch (error) { show(error instanceof Error ? error.message : "Unable to load history", "error"); }
                      finally { setHistoryBusy(null); }
                    }}>{historyBusy === x.profileId ? "Loading history…" : history[x.profileId] ? "Hide programme history" : "View full programme history"}</Button>
                    {history[x.profileId] && <div className="account-history-list">
                      {history[x.profileId].programmes.map((programme: any) => <section key={programme.programmeId}>
                        <strong>{programme.programmeName} · {programme.membershipStatus}</strong>
                        <small>{programme.currentXp} current XP · {programme.lifetimeXp} lifetime XP · Level {programme.level} · {programme.streak} attendance streak</small>
                        <b>Attendance ({programme.attendance.length})</b>
                        {programme.attendance.length ? <ul>{programme.attendance.map((record: any, index: number) => <li key={`${record.attended_at}-${index}`}>{record.attendance_date} · {record.session__event__title || "QR attendance"}</li>)}</ul> : <small>No attendance records</small>}
                        <b>Points ({programme.points.length})</b>
                        {programme.points.length ? <ul>{programme.points.map((record: any, index: number) => <li key={`${record.created_at}-${index}`}>{record.amount > 0 ? "+" : ""}{record.amount} XP · {record.reason} · {new Date(record.created_at).toLocaleDateString()}</li>)}</ul> : <small>No points transactions</small>}
                        <b>Group history ({programme.groups.length})</b>
                        {programme.groups.length ? <ul>{programme.groups.map((record: any, index: number) => <li key={`${record.group__name}-${index}`}>{record.group__name} · {record.status} · {Number(record.group__xp || 0).toLocaleString()} group XP · {new Date(record.joined_at).toLocaleDateString()}{record.left_at ? ` – ${new Date(record.left_at).toLocaleDateString()}` : " – present"}</li>)}</ul> : <small>No group history</small>}
                      </section>)}
                    </div>}
                  </div>
                  {role === "admin" && x.role !== "admin" && <label>
                    Reassign default programme
                    <select value={x.programmeId || ""} onChange={(e) => {
                      const programmeId = Number(e.target.value);
                      if (!programmeId || programmeId === x.programmeId) return;
                      setConfirm({ kind: "reassign", id: x.userId, name: x.gamertag, programmeId });
                    }}>
                      <option value="">Select programme</option>
                      {programmes.filter((programme) => programme.active && programme.status === "active").map((programme) => <option key={programme.id} value={programme.id}>{programme.name}</option>)}
                    </select>
                    <small className="muted">Reassignment permanently deletes all points across every programme after confirmation. Attendance and historical group records are retained.</small>
                  </label>}
                  {x.role === "youth" && (
                    <label className="account-avatar-control">
                      Profile picture
                      <select
                        value={x.avatar || "alex"}
                        disabled={!x.isActive || (role === "worker" && !x.canEdit)}
                        onChange={async (e) => {
                          try {
                            await api("/worker/avatar/", {
                              method: "POST",
                              body: JSON.stringify({
                                profileId: x.profileId,
                                avatar: e.target.value,
                              }),
                            });
                            setItems((v) =>
                              v.map((y) =>
                                y.profileId === x.profileId
                                  ? { ...y, avatar: e.target.value }
                                  : y,
                              ),
                            );
                            show("Avatar updated", "success");
                          } catch (err) {
                            show(
                              err instanceof Error
                                ? err.message
                                : "Unable to update avatar",
                              "error",
                            );
                          }
                        }}
                      >
                        {avatarOptions.map((a, i) => (
                          <option key={a} value={a}>
                            Avatar {String(i + 1).padStart(2, "0")}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <div className="account-actions">
                    {role === "worker" && !x.canEdit && <small className="muted">Read-only: you are not assigned to this young person's current programme.</small>}
                    <Button
                      variant="secondary"
                      disabled={role === "worker"}
                      icon={x.isActive ? ShieldOff : ShieldCheck}
                      onClick={() =>
                        setConfirm({
                          kind: "access",
                          id: x.userId,
                          active: x.isActive,
                          name: x.gamertag,
                        })
                      }
                    >
                      {x.isActive ? "Revoke access" : "Restore access"}
                    </Button>
                    {x.userId !== undefined && (
                      <Button
                        variant="ghost"
                        disabled={role === "worker"}
                        icon={Trash2}
                        className="delete-action"
                        onClick={() =>
                          setConfirm({
                            kind: "delete",
                            id: x.userId,
                            name: x.gamertag,
                          })
                        }
                      >
                        Delete
                      </Button>
                    )}
                  </div>
                </div>
              </details>
            ))}
            {!filtered.length && !query.trim() && (
              <div className="account-search-empty">
                <Users size={24} />
                <strong>{t("noPlayerAccounts")}</strong>
                <span>{t("accountsAppearHere")}</span>
              </div>
            )}
          </div>
          {(meta.hasMore || meta.page > 1) && (
            <div className="top-actions account-pagination">
              <Button
                variant="secondary"
                disabled={meta.page <= 1}
                onClick={async () => {
                  const r = await api<any>(
                    `/staff/accounts/?role=${encodeURIComponent(tab)}&q=${encodeURIComponent(query)}&page=${meta.page - 1}&limit=40`,
                  );
                  setItems(r.items || []);
                  setMeta(r);
                }}
              >
                {t("previous")}
              </Button>
              <span className="muted">Page {meta.page}</span>
              <Button
                variant="secondary"
                onClick={async () => {
                  const r = await api<any>(
                    `/staff/accounts/?role=${encodeURIComponent(tab)}&q=${encodeURIComponent(query)}&page=${meta.page + 1}&limit=40`,
                  );
                  setItems(r.items || []);
                  setMeta(r);
                }}
              >
                {t("next")}
              </Button>
            </div>
          )}
        </Card>
      </div>
      <ConfirmDialog
        open={!!confirm}
        title={
          confirm?.kind === "reassign"
            ? "Reassign programme and reset points?"
            : confirm?.kind === "delete"
              ? "Delete account?"
              : confirm?.active
                ? "Revoke account access?"
                : "Restore account access?"
        }
        body={
          confirm?.kind === "reassign"
            ? `This permanently deletes all XP transactions, points requests, achievements and progress for ${confirm?.name} across every programme, including points already awarded. Attendance and historical group membership records are retained. Game performance remains but prior XP-awarded figures are cleared. Older group opening balances may include unattributed historical XP and cannot be individually recalculated. This cannot be undone.`
            : confirm?.kind === "delete"
              ? `This permanently removes sign-in access for ${confirm?.name}. Youth Quest will preserve their historical records and audit history.`
              : `${confirm?.active ? "They will no longer be able to sign in until access is restored." : "They will be able to sign in again."}`
        }
        confirmLabel={
          confirm?.kind === "reassign"
            ? "Delete points and reassign"
            : confirm?.kind === "delete"
              ? "Delete account"
              : confirm?.active
                ? "Revoke access"
                : "Restore access"
        }
        danger={confirm?.kind === "delete" || confirm?.kind === "reassign" || confirm?.active}
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          const c = confirm;
          setConfirm(null);
          await accountAction(
            c.kind === "delete"
              ? { action: "delete", userId: c.id }
              : c.kind === "reassign"
                ? { action: "reassign_programme", userId: c.id, programmeId: c.programmeId, confirmResetPoints: true }
                : { action: "set_access", userId: c.id, active: !c.active },
            c.kind === "delete"
              ? "Account deleted"
              : c.kind === "reassign"
                ? "Programme reassigned and all points deleted"
                : c.active
                  ? "Access revoked"
                  : "Access restored",
          );
        }}
      />
    </div>
  );
}
