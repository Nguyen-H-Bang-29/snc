# SNC — project rules (extends ~/.claude/CLAUDE.md)

- Source of truth: `docs/SPEC.md` and `docs/openapi.yaml`. Only the main checkout changes them: on `main` for a
  change one worktree can finish alone, on a feature branch for anything bigger (see *Feature branches*). The
  `backend` and `frontend` worktrees never edit the contract.
- If implementation reveals a spec gap, stop and propose a spec change rather than diverging.
- Money is integer VND (`bigint` / `int`). Never floats. Rounding per SPEC §4.
- Timestamps: `timestamptz` UTC in storage/API (ISO 8601 with offset); display `Asia/Ho_Chi_Minh`.
- Authorization = invite-tree activeness (SPEC §4), checked on every request. No JWTs.
- UI copy in Vietnamese; identifiers, comments, commits in English.
- Mobile-first: design at 360 px width; primary actions ≤ 2 taps from home.

## Feature branches — no half state on `main`

`main` is what gets deployed, so every commit on it must be a whole, working state. A change that needs more
than one worktree to be complete (a contract change with a backend and a frontend half, a migration plus its UI,
halves that do not work with each other's old version) never lands on `main` piece by piece:

1. Cut `feat/<spec-version>-<slug>` from `main` (e.g. `feat/v0.23-reusable-invites`) and commit the SPEC and
   openapi change there, not on `main`.
2. Each worktree branches from the feature branch and opens its PR **against the feature branch**, not `main`.
3. When every half is merged into the feature branch and the full backend and frontend suites pass on it, open
   one PR from the feature branch to `main`. Merge that, then deploy. Never deploy from a feature branch.

A change one worktree can finish alone, and that works with what is deployed, still goes straight to `main` by
PR. `docs/FINDINGS.md` stays on `main` in every case: an entry for feature-branch work names the branch, so the
owners know what to branch from and where to open their PR.

## Cross-worktree findings — every iteration

- **At the start of every iteration**, read `/home/bang/projects/snc/docs/FINDINGS.md`. Use that
  absolute path, which is the main checkout: a worktree's rebased copy may be stale. Act on the
  open entries whose owner is your worktree.
- Anything you find about **another** worktree (contract deviation, bug, shared-env interference)
  goes into that file on `main` as a new entry, following the rules at its top. Don't patch the
  other tree, and don't silently work around the problem without recording it.
- When you fix an entry you own, move it to **Resolved** with the commit sha.
