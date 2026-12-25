# Git Workflow

Historical branch `feature/bootstrap-002-event-spine`, HEAD `2007583`, commit `test(architecture): enforce package boundaries`. This branch was not visible on the connected GitHub remote during hand-off.

Recon:
```bash
pwd
git status --short --branch
git log -n 25 --oneline --decorate
git branch -avv
git remote -v
git diff --stat
git diff --cached --stat
git status --short --untracked-files=all
```
Preserve untracked artifacts. Stage explicit paths only. Never clean artifacts or broadly stage by default.
