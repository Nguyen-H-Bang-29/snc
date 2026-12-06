# SNC — project rules (extends ~/.claude/CLAUDE.md)

- Source of truth: `docs/SPEC.md` and `docs/openapi.yaml`. Change them **only on `main`**;
  feature worktrees (`backend`, `frontend`) rebase onto main and never fork the contract.
- If implementation reveals a spec gap, stop and propose a spec change rather than diverging.
- Money is integer VND (`bigint` / `int`). Never floats. Rounding per SPEC §4.
- Timestamps: `timestamptz` UTC in storage/API (ISO 8601 with offset); display `Asia/Ho_Chi_Minh`.
- Authorization = invite-tree activeness (SPEC §4), checked on every request. No JWTs.
- UI copy in Vietnamese; identifiers, comments, commits in English.
- Mobile-first: design at 360 px width; primary actions ≤ 2 taps from home.

## Cross-worktree findings — every iteration

- **At the start of every iteration**, read `/home/bang/projects/snc/docs/FINDINGS.md`. Use that
  absolute path, which is the main checkout: a worktree's rebased copy may be stale. Act on the
  open entries whose owner is your worktree.
- Anything you find about **another** worktree (contract deviation, bug, shared-env interference)
  goes into that file on `main` as a new entry, following the rules at its top. Don't patch the
  other tree, and don't silently work around the problem without recording it.
- When you fix an entry you own, move it to **Resolved** with the commit sha.
