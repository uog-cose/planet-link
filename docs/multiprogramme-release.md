# Multi-programme release notes

This release adds programme membership administration and programme-scoped participant progress while preserving historical attendance and group membership records.

## Included

- Programme membership records support active/archived status, assignment metadata, audit reasons, restoration, and multiple active programme memberships per account.
- Administrators can assign multiple programmes to young people and youth workers at account creation or later. Youth workers can create young people only in the programme they are currently assigned to.
- The global programme selector is available to admins, workers, and young people who have more than one active programme membership. Worker pages use the selected programme for editing and awards.
- Youth workers can read all young people, linked programme memberships, and historical attendance, XP transactions, and group membership records. Write APIs remain limited to the currently selected programme; administrators retain organisation-wide access.
- XP, level, attendance streak, attendance-day overrides, daily login records, and attendance uniqueness are programme-scoped. Legacy profile counters are mirrored only for the profile's currently selected programme for compatibility with older code.
- Milestone badges are programme-scoped; unscoped legacy badges remain visible as shared achievements.
- Reassignment requires an explicit confirmation flag and deletes the participant's XP transactions, point requests, badges, mutable progress, daily-login streak records, and XP-awarded figures on game attempts. Attendance and group membership history are retained. Group totals are recalculated from the remaining contribution ledger plus the historical opening balance.
- Programme deletion removes the currently known `PROTECT` dependencies inside one transaction and returns a controlled conflict if an additional protected dependency prevents deletion.
- Dashboard card headings were de-duplicated. Notification components, routes, retention, and settings are intentionally not changed.

## Important data behaviour

A reassignment is irreversible. It clears the participant's points and programme progress across all programme memberships, not just the old default programme. It retains attendance and group membership history. Existing group opening balances created before contribution-level XP tracking may contain XP that cannot be attributed to an individual; that unattributed historical balance remains in the group total.

Archiving a membership does not delete its historical records or progress. Restoring that membership makes the retained progress available again. Programme membership is separate from group membership: group history is preserved when a programme membership is archived.

## Apply and verify

Apply this patch to the matching repository snapshot/branch. Do not apply it over a different working tree without reviewing `git status` and resolving conflicts first.

From the repository root:

```bash
git apply --check ~/Downloads/planet-link-multiprogramme-release.patch
git apply ~/Downloads/planet-link-multiprogramme-release.patch
```

Run the backend checks using the project's Docker Compose environment:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build

docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python manage.py check
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python manage.py makemigrations --check --dry-run
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python manage.py migrate
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python manage.py test core.tests
```

Then build the frontend:

```bash
cd frontend
npm install
npm run lint
npm run build
```

Do not deploy until migrations and tests pass against a database copy representative of production. Take a verified PostgreSQL backup first. The migrations add fields and constraints and backfill existing attendance, membership, progress, and point-request rows.

## Release smoke test

1. Sign in as admin. Create a youth account and a worker account with two active programme memberships each.
2. Sign in as that worker. Switch between the two assigned programmes using the header selector. Confirm the selector cannot switch to an unassigned programme.
3. Open Participants and Accounts. Confirm the worker can find young people from both programmes, see linked memberships, and open full history. Confirm avatar editing is disabled for a person outside the selected programme.
4. In a programme where the worker is assigned, create/edit a group, assign a member, and configure a group milestone. Switch to an unassigned programme and confirm all write controls are disabled and corresponding API writes are rejected.
5. Award points in programme A, switch to programme B, and confirm the same young person has independent points, levels, milestones, attendance streak, and daily-login records. Switch back and confirm programme A values remain.
6. Record QR attendance in both programmes on the same local date. Confirm each programme records its own attendance once and calculates its own streak. Confirm duplicate scans in the same programme do not award twice.
7. Archive a membership and confirm the person disappears from active programme lists while history remains visible. Restore it and confirm prior programme progress returns.
8. Reassign a test young person. Confirm the confirmation dialog explains the reset, points and mutable progress are cleared, game-attempt XP figures are zeroed, and attendance/group history remains.
9. Delete a disposable programme with events, attendance sessions, check-ins, groups, group contributions, challenges, attempts, and drawings. Confirm deletion succeeds; if any newly added protected relationship exists, confirm the API returns a controlled 409 and the transaction leaves the programme intact.
10. Confirm the notification bell, notification panel, sounds, preferences, and notification retention behave exactly as before.

## Verification status of the generated patch

The generated patch has passed Python bytecode compilation, Python AST parsing, whitespace checks, and TypeScript syntax parsing. This build environment did not have Django, frontend dependencies, Docker, or a PostgreSQL service available, so Django migrations/tests, the full frontend build, database integration tests, and browser E2E tests have not been executed here. Those commands above are required before production deployment.
