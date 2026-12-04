from pathlib import Path
from datetime import datetime
import shutil
import sys

frontend = Path("frontend/src/pages/staff/SkillsConfig.tsx")
backend = Path("backend/api/youth.py")

for path in (frontend, backend):
    if not path.exists():
        sys.exit(f"ERROR: {path} not found. Run this from the project root.")

f = frontend.read_text()
b = backend.read_text()

# Check all expected code before changing anything.
checks = [
    (f, '[progress, setProgress] = useState<any>({'),
    (f, 'const progressSkills = useMemo(() => {'),
    (f, '              Progress %\n              <input'),
    (f, 'progress: Number(progress.value),'),
    (b, "if actor.role=='youth':"),
    (b, "'items': [serialize(x) for x in qs]"),
]

for content, expected in checks:
    if expected not in content:
        sys.exit(f"STOP: Expected code not found:\n{expected}\nNo files changed.")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
for path in (frontend, backend):
    shutil.copy2(path, path.with_name(path.name + f".bak_{stamp}"))

# BACKEND: allow worker/admin to request skill progress for one
# programme-scoped young person.
old = """        if actor.role=='youth':
            assigned_ids=set(SkillAssignment.objects.filter(active=True).filter(models.Q(target_profile=actor)|models.Q(target_group__members=actor,target_group__programme=programme)).values_list('skill_id',flat=True))
            return ok({'items':[serialize(x,actor) for x in qs if x.id in assigned_ids]})
        rewards = list("""
new = """        if actor.role=='youth':
            assigned_ids=set(SkillAssignment.objects.filter(active=True).filter(models.Q(target_profile=actor)|models.Q(target_group__members=actor,target_group__programme=programme)).values_list('skill_id',flat=True))
            return ok({'items':[serialize(x,actor) for x in qs if x.id in assigned_ids]})

        progress_target = None
        requested_profile_id = request.GET.get('profileId')
        if requested_profile_id:
            try:
                progress_target = profiles_in_programme(programme).get(
                    id=int(requested_profile_id)
                )
            except (TypeError, ValueError, Profile.DoesNotExist):
                return ok({'detail': 'Young person not found'}, 404)

        rewards = list("""
if old not in b:
    sys.exit("STOP: Backend insertion point not found. No changes made.")

b = b.replace(old, new, 1)

old = "'items': [serialize(x) for x in qs],"
new = "'items': [serialize(x, progress_target) for x in qs],"
if old not in b:
    sys.exit("STOP: Backend serialization line not found.")
b = b.replace(old, new, 1)

# FRONTEND: keep a separate list of skills loaded for the selected youth.
old = """    [items, setItems] = useState<any[]>([]),
    [youth, setYouth] = useState<any[]>([]),"""
new = """    [items, setItems] = useState<any[]>([]),
    [progressItems, setProgressItems] = useState<any[]>([]),
    [youth, setYouth] = useState<any[]>([]),"""
if old not in f:
    sys.exit("STOP: Frontend state insertion point not found.")
f = f.replace(old, new, 1)

old = """    return items.filter((skill) => assignedIds.has(String(skill.id)));
  }, [items, youth, progress.profileId]);

  const filteredItems"""
new = """    return progressItems.filter((skill) => assignedIds.has(String(skill.id)));
  }, [progressItems, youth, progress.profileId]);

  const selectedProgressSkill = progressSkills.find(
    (skill) => String(skill.id) === String(progress.skillId),
  );
  const savedProgress = Number(selectedProgressSkill?.progress || 0);
  const skillMilestones = selectedProgressSkill?.milestones || [];

  const filteredItems"""
if old not in f:
    sys.exit("STOP: progressSkills insertion point not found.")
f = f.replace(old, new, 1)

# FRONTEND: selecting a young person loads their persisted progress.
old = """              onChange={(v) =>
                setProgress({ ...progress, profileId: v, skillId: "" })
              }
              placeholder="Choose"
              searchPlaceholder="Search young person…"
              options={youth.map((x) => ({ value: x.id, label: x.name }))}
            />
            <label>
              Assigned skill"""
new = """              onChange={async (v) => {
                setProgress({ profileId: v, skillId: "", value: 0 });
                setProgressItems([]);
                if (!v) return;
                try {
                  const result = await api<any>(
                    `/skills/?profileId=${encodeURIComponent(String(v))}`,
                  );
                  setProgressItems(result.items || []);
                } catch (e) {
                  show(
                    e instanceof Error ? e.message : "Unable to load player progress",
                    "error",
                  );
                }
              }}
              placeholder="Choose"
              searchPlaceholder="Search young person…"
              options={youth.map((x) => ({ value: x.id, label: x.name }))}
            />
            <label>
              Assigned skill"""
if old not in f:
    sys.exit("STOP: Young person selector block not found.")
f = f.replace(old, new, 1)

# FRONTEND: when a skill is selected, display its saved progress.
old = """                onChange={(e) =>
                  setProgress({ ...progress, skillId: e.target.value })
                }
              >
                <option value="">
                  {!progress.profileId
                    ? "Choose a young person first"
                    : progressSkills.length
                      ? "Choose an assigned skill"
                      : "No skills assigned"}
                </option>
                {progressSkills.map((x: any) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Progress %
              <input
                type="number"
                min="0"
                max="100"
                value={progress.value}
                onChange={(e) =>
                  setProgress({
                    ...progress,
                    value: Math.round(Number(e.target.value) || 0) || 0,
                  })
                }
              />
            </label>"""
new = """                onChange={(e) => {
                  const selected = progressSkills.find(
                    (skill: any) => String(skill.id) === e.target.value,
                  );
                  setProgress({
                    ...progress,
                    skillId: e.target.value,
                    value: Number(selected?.progress || 0),
                  });
                }}
              >
                <option value="">
                  {!progress.profileId
                    ? "Choose a young person first"
                    : progressSkills.length
                      ? "Choose an assigned skill"
                      : "No skills assigned"}
                </option>
                {progressSkills.map((x: any) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Milestone
              <select
                value={String(progress.value)}
                disabled={!progress.skillId}
                onChange={(e) =>
                  setProgress({ ...progress, value: Number(e.target.value) })
                }
              >
                {!skillMilestones.some(
                  (m: any) => Number(m.progress) === Number(progress.value),
                ) && (
                  <option value={String(progress.value)}>
                    Current progress ({progress.value}%)
                  </option>
                )}
                {skillMilestones
                  .filter(
                    (m: any) =>
                      Number(m.progress) > savedProgress ||
                      Number(m.progress) === Number(progress.value),
                  )
                  .map((m: any) => (
                    <option key={m.id} value={String(m.progress)}>
                      {m.name} ({m.progress}%)
                    </option>
                  ))}
                {skillMilestones.length === 0 && (
                  <option value="0">No milestones configured</option>
                )}
              </select>
              <small>
                Current saved progress: {savedProgress}%
              </small>
            </label>"""
if old not in f:
    sys.exit("STOP: Progress input block not found.")
f = f.replace(old, new, 1)

# FRONTEND: refresh persisted progress after a successful save.
old = """                show(
                  (r.awarded || []).length
                    ? `Progress saved — ${(r.awarded || []).map((x: any) => `${x.name}: +${x.xp} XP`).join(", ")}`
                    : "Player progress saved successfully",
                  "success",
                );"""
new = """                const refreshed = await api<any>(
                  `/skills/?profileId=${encodeURIComponent(String(progress.profileId))}`,
                );
                setProgressItems(refreshed.items || []);
                setProgress((current: any) => ({
                  ...current,
                  value: Number(r.progress ?? current.value),
                }));
                show(
                  (r.awarded || []).length
                    ? `Progress saved — ${(r.awarded || []).map((x: any) => `${x.name}: +${x.xp} XP`).join(", ")}`
                    : "Player progress saved successfully",
                  "success",
                );"""
if old not in f:
    sys.exit("STOP: Save success block not found.")
f = f.replace(old, new, 1)

# Save both files only after all replacements have succeeded.
backend.write_text(b)
frontend.write_text(f)

print("SUCCESS: Milestone progress patch applied.")
print(f"Backups created with suffix: .bak_{stamp}")
print("No database migrations were made.")
