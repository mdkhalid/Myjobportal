# RLS app-role cutover runbook (F-MEM-05)

Goal: run the API/workers as the non-owner `myjobportal_app` role with
`FORCE ROW LEVEL SECURITY` so user-isolation policies enforce at the
database level (defense in depth behind the `user_id` query scoping).

## Groundwork shipped (migration `phase5_002`)

- `myjobportal_app` is LOGIN-capable (password set by ops, never in repo).
- `FORCE ROW LEVEL SECURITY` on all 29 user-scoped tables + 2 child tables
  (policies themselves unchanged from `phase2_010`/`phase4_001`).
- Settings: `DATABASE_URL_APP` (non-owner DSN; preferred over owner DSN,
  below PgBouncer) and `RLS_FORCE` (must match DB state; documentation flag).

## Cutover steps (staging → prod)

1. Set a password: `ALTER ROLE myjobportal_app WITH PASSWORD '<from secret manager>';`
2. Apply migrations: `alembic upgrade head` (now at `phase5_002`).
3. Point the app at the role: `DATABASE_URL_APP=postgresql+asyncpg://myjobportal_app:<pw>@<host>:5432/<db>` and `RLS_FORCE=true`. Rolling-deploy API + workers together.
4. Smoke: signup → upload resume → run matching → generation. All worker paths set `app.user_id` via `ScopedAsyncSession`/`set_user_context`.
5. Verify: as the app role with no `app.user_id` set, user-scoped tables return 0 rows; during a user session only that user's rows are visible (see `tests/run_rls_check.py`).

## Rollback

- App: unset `DATABASE_URL_APP` (owner DSN resumes) — policies stop enforcing for the owner.
- Schema: `alembic downgrade phase5_001` removes FORCE (policies stay enabled).

## Notes

- Alembic migrations run as the owner/migrator role, unchanged.
- Admin-wide reads use the owner connection until the app role is wired
  everywhere; break-glass/audit paths already scope by actor.
- Local dev: default (owner) connection still works with `RLS_FORCE=false`;
  tests prove enforcement via `SET ROLE myjobportal_app`.
