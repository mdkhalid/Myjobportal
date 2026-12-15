import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import TaskRun, TaskStatus, User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.matching.tasks_router import (
    admin_get_task,
    admin_list_tasks,
    replay_task,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        admin = User(
            email=f"tasks-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Tasks Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        user = User(
            email=f"tasks-user-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Tasks User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([admin, user])
        await db.commit()

        def make_task(*, name: str, status: TaskStatus, payload: dict) -> TaskRun:
            return TaskRun(
                task_name=name,
                queue="default",
                status=status,
                payload=payload,
                user_id=str(user.id),
                correlation_id=str(uuid.uuid4()),
            )

        unsupported_dead = make_task(name="run_matching_agent", status=TaskStatus.dead, payload={})
        failed_parse = make_task(
            name="parse_resume",
            status=TaskStatus.failed,
            payload={"resume_id": str(uuid.uuid4())},
        )
        succeeded_parse = make_task(
            name="parse_resume",
            status=TaskStatus.succeeded,
            payload={"resume_id": str(uuid.uuid4())},
        )
        queued_parse = make_task(
            name="parse_resume",
            status=TaskStatus.queued,
            payload={"resume_id": str(uuid.uuid4())},
        )
        db.add_all([unsupported_dead, failed_parse, succeeded_parse, queued_parse])
        await db.commit()

        # Non-admins are rejected at the service layer.
        try:
            await admin_list_tasks(db, user)
        except ApiError as exc:
            _check(exc.status_code == 403 and exc.code == "FORBIDDEN", "non-admin list must be 403")
        else:
            _check(False, "non-admin list must raise")

        # List + filters.
        all_rows = await admin_list_tasks(db, admin, limit=200)
        all_ids = {row["id"] for row in all_rows}
        _check(
            {
                str(unsupported_dead.id),
                str(failed_parse.id),
                str(succeeded_parse.id),
                str(queued_parse.id),
            }
            <= all_ids,
            "seeded tasks must appear in admin list",
        )

        failed_rows = await admin_list_tasks(db, admin, status="failed")
        _check(
            all(row["status"] == "failed" for row in failed_rows),
            "status filter must return only failed",
        )
        _check(
            any(row["id"] == str(failed_parse.id) for row in failed_rows),
            "failed parse task must be in failed filter",
        )

        by_name = await admin_list_tasks(db, admin, task_name="run_matching_agent")
        _check(
            all(row["task_name"] == "run_matching_agent" for row in by_name)
            and any(row["id"] == str(unsupported_dead.id) for row in by_name),
            "task_name filter",
        )

        by_user = await admin_list_tasks(db, admin, user_id=str(user.id))
        _check(
            all(row["user_id"] == str(user.id) for row in by_user),
            "user_id filter",
        )

        # Detail + 404.
        detail = await admin_get_task(db, admin, str(unsupported_dead.id))
        _check(detail["task_name"] == "run_matching_agent" and "payload" in detail, "admin detail")
        try:
            await admin_get_task(db, admin, str(uuid.uuid4()))
        except ApiError as exc:
            _check(exc.status_code == 404, "missing task detail must be 404")
        else:
            _check(False, "missing detail must raise")

        # Replay state guards (idempotency): succeeded / in-flight / unsupported type.
        async def expect_replay_error(task: TaskRun, status_code: int, code: str) -> None:
            try:
                await replay_task(db, admin, str(task.id))
            except ApiError as exc:
                _check(
                    exc.status_code == status_code and exc.code == code,
                    f"expected {status_code} {code}, got {exc.status_code} {exc.code}",
                )
                return
            _check(False, f"replay of {task.task_name}/{task.status} must raise {code}")

        await expect_replay_error(succeeded_parse, 409, "TASK_ALREADY_SUCCEEDED")
        await expect_replay_error(queued_parse, 409, "TASK_NOT_FINISHED")
        await expect_replay_error(unsupported_dead, 409, "REPLAY_UNSUPPORTED")

        # Unsupported/guarded replays must not mutate the dead task.
        await db.refresh(unsupported_dead)
        _check(
            unsupported_dead.status == TaskStatus.dead
            and not (unsupported_dead.payload or {}).get("replays"),
            "unsupported dead task must remain untouched",
        )

        # Failed parse replay: handler runs, the missing resume 404s, and the
        # failure is recorded as an audited replay attempt.
        try:
            await replay_task(db, admin, str(failed_parse.id))
        except ApiError as exc:
            _check(
                exc.status_code == 404 and exc.code == "NOT_FOUND",
                f"replay handler should surface 404 NOT_FOUND, got {exc.status_code} {exc.code}",
            )
        else:
            _check(False, "replay of a missing resume must raise")

        reloaded = await db.get(TaskRun, failed_parse.id)
        _check(reloaded is not None, "task still exists after replay")
        _check(reloaded.status == TaskStatus.failed, "task returns to failed after handler error")
        _check(
            int(reloaded.attempts or 0) == 1,
            f"attempts incremented once, got {reloaded.attempts}",
        )
        replays = (reloaded.payload or {}).get("replays") or []
        _check(len(replays) == 1 and replays[0].get("ok") is False, "one failed replay audit entry")
        _check(
            replays[0].get("by") == str(admin.id)
            and replays[0].get("from_status") == "failed"
            and replays[0].get("at"),
            "audit entry records actor, origin status, and time",
        )
        _check("Resume not found" in (reloaded.error or ""), "handler error captured on task")

    print("admin tasks check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
