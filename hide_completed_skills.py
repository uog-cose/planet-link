from pathlib import Path
from datetime import datetime
import shutil
import sys

path = Path("frontend/src/pages/staff/SkillsConfig.tsx")

if not path.exists():
    sys.exit("ERROR: Run this from the youth_quest3 project root.")

s = path.read_text()

old_filter = """    return progressItems.filter((skill) => assignedIds.has(String(skill.id)));"""

new_filter = """    return progressItems.filter(
      (skill) =>
        assignedIds.has(String(skill.id)) && !skill.completed,
    );"""

old_refresh = """                setProgressItems(refreshed.items || []);
                setProgress((current: any) => ({
                  ...current,
                  value: Number(r.progress ?? current.value),
                }));"""

new_refresh = """                const refreshedItems = refreshed.items || [];
                setProgressItems(refreshedItems);
                setProgress((current: any) => ({
                  ...current,
                  skillId: r.completed ? "" : current.skillId,
                  value: Number(r.progress ?? current.value),
                }));"""

if s.count(old_filter) != 1:
    sys.exit("STOP: Could not uniquely identify the assigned-skills filter. No changes made.")

if s.count(old_refresh) != 1:
    sys.exit("STOP: Could not uniquely identify the save-refresh block. No changes made.")

backup = path.with_name(
    path.name + ".bak_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)

s = s.replace(old_filter, new_filter, 1)
s = s.replace(old_refresh, new_refresh, 1)
path.write_text(s)

print("SUCCESS: Completed skills are now hidden from the assigned-skill dropdown.")
print(f"Backup: {backup}")
