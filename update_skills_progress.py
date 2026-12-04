from pathlib import Path
from datetime import datetime
import shutil
import sys

root = Path.cwd()
frontend = root / "frontend/src/pages/staff/SkillsConfig.tsx"
backend = root / "backend/api/youth.py"

if not frontend.exists() or not backend.exists():
    sys.exit(
        "ERROR: Run this script from the youth_quest3 project root. "
        "Could not find the expected frontend/backend files."
    )

source = frontend.read_text()
backend_source = backend.read_text()

required = [
    'const progressSkills = useMemo(',
    '/skills/progress/',
    'completedMilestones',
]

missing = [item for item in required if item not in source + backend_source]
if missing:
    sys.exit(f"STOP: Expected code not found: {missing}. No files changed.")

print("Inspection successful.")
print("Worker Skills UI currently submits a percentage to /skills/progress/.")
print("Backend supports milestone thresholds and returns awarded milestone details.")
print()
print("No automatic edit made: the exact JSX and state structure must be checked")
print("before replacing the percentage input safely.")
print()
print("Please run these commands and paste the output:")
print()
print("sed -n '1,115p' frontend/src/pages/staff/SkillsConfig.tsx")
print("sed -n '400,510p' frontend/src/pages/staff/SkillsConfig.tsx")
