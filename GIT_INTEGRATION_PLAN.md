# Patient360 — Safe Git Integration Plan (For Future Execution)

**Do NOT execute these commands until explicitly approved by the repository owner.**

---

## Current Branch Topology
- `origin/main`: `133d0af` (PRs #1, #2, #3 already merged on GitHub)
- `main` (local): `f4e9a4f` (0 unique commits; cleanly 21 commits behind `origin/main`)
- `fix-workspaces-test`: `8df54ce` (1 commit ahead of `origin/main`) + verified uncommitted Phase 1–5.1 changes

---

## Step-by-Step Future Integration Commands

### 1. Stage and Commit Verified Changes on `fix-workspaces-test`
```powershell
# Verify working tree before staging
git status --short

# Stage code, tests, infrastructure, and release docs (exclude .env and runtime DBs — already gitignored)
git add -A

# Review staged diff summary to confirm zero secrets or unintended files
git diff --cached --stat

# Commit on fix-workspaces-test
git commit -m "fix: harden auth, local infra parity, frontend API consolidation, and production readiness"
```

### 2. Fast-Forward Local `main` to Match `origin/main`
```powershell
git fetch origin
git checkout main
git merge --ff-only origin/main
```

### 3. Integrate `fix-workspaces-test` into `main`
```powershell
git merge --no-ff fix-workspaces-test -m "Merge fix-workspaces-test: complete Phases 1-6 local rebuild and verification"
```

### 4. Final Pre-Push Verification on `main`
```powershell
.venv\Scripts\python.exe -m ruff check backend tests evaluation scripts
.venv\Scripts\python.exe -m mypy backend evaluation scripts
.venv\Scripts\python.exe -m pytest --tb=short
Set-Location frontend; npm run type-check; npm run test; npm run build; Set-Location ..
```

### 5. Push `main` (and Optionally `fix-workspaces-test`) to `origin`
```powershell
git push origin main
```

---

## Rollback Safety
Full repository history prior to Phase 1 is preserved in:
`E:\project\Patient360_backups\Patient360-full-20261216-105409.bundle`
