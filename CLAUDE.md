# SNC — project rules (extends ~/.claude/CLAUDE.md)

- Source of truth: `docs/SPEC.md` and `docs/openapi.yaml`. Change them **only on `main`**;
  feature worktrees (`backend`, `frontend`) rebase onto main and never fork the contract.
- If implementation reveals a spec gap, stop and propose a spec change rather than diverging.
- Money is integer VND (`bigint` / `int`). Never floats. Rounding per SPEC §4.
- Timestamps: `timestamptz` UTC in storage/API (ISO 8601 with offset); display `Asia/Ho_Chi_Minh`.
- Authorization = invite-tree activeness (SPEC §4), checked on every request. No JWTs.
- UI copy in Vietnamese; identifiers, comments, commits in English.
- Mobile-first: design at 360 px width; primary actions ≤ 2 taps from home.
