import asyncio
import io
import sys
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import TaskRun, TaskStatus, User, UserProfile, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.memory.export import (
    create_export_task,
    download_export,
    get_export_status,
    purge_expired_exports,
    request_memory_export,
)
from app.modules.memory.service import create_answer, create_fact
from app.modules.portals.service import record_consent


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"export-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Export Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"export-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()
        db.add_all([UserProfile(user_id=user.id), UserProfile(user_id=other.id)])
        await db.commit()
        await db.refresh(user)
        await db.refresh(other)

        await create_fact(
            db,
            user,
            kind="contact",
            fact_key="contact.email",
            value="exporter@example.com",
            source="user_edit",
            confidence=0.9,
        )
        await create_answer(
            db,
            user,
            question_text="Are you authorized to work in the EU?",
            answer=True,
            answer_type="boolean",
            consent_to_reuse=True,
            source="application_answer",
        )
        await record_consent(db, user, scope="memory_learning", version="v1", granted=False)

        task = await request_memory_export(db, user)
        _check(
            str(task.status) == "TaskStatus.succeeded" or task.status == TaskStatus.succeeded,
            f"export must succeed, got {task.status} error={task.error}",
        )
        payload = dict(task.payload or {})
        _check(payload.get("file_name") == "memory-export.zip", f"bad payload {payload}")
        _check(
            (payload.get("counts") or {}).get("consents") == 1,
            f"consent count must be in payload, got {payload.get('counts')}",
        )

        status = await get_export_status(db, user, str(task.id))
        _check(status["status"] == "succeeded", f"bad status {status}")
        _check(status["download_url"] is not None, "succeeded export must carry download_url")
        _check(status["counts"]["facts"] >= 1, "counts must include facts")

        data, file_name = await download_export(db, user, str(task.id))
        _check(file_name == "memory-export.zip", f"bad file name {file_name}")
        archive = zipfile.ZipFile(io.BytesIO(data))
        _check(archive.testzip() is None, "zip must be valid")
        for name in ("manifest.json", "facts.json", "answers.json", "consents.json", "events.json"):
            _check(name in archive.namelist(), f"zip missing {name}")
        _check(
            b"exporter@example.com" in archive.read("facts.json"),
            "facts.json must contain the fact value",
        )
        _check(b"memory_learning" in archive.read("consents.json"), "consents.json incomplete")

        # Cross-user access is a 404 for both status and download.
        for coro in (
            get_export_status(db, other, str(task.id)),
            download_export(db, other, str(task.id)),
        ):
            try:
                await coro
            except ApiError as exc:
                _check(exc.status_code == 404, f"cross-user must be 404, got {exc.status_code}")
            else:
                _check(False, "cross-user export access must fail")

        # A queued (not yet run) export cannot be downloaded.
        queued = await create_export_task(db, user)
        try:
            await download_export(db, user, str(queued.id))
        except ApiError as exc:
            _check(exc.status_code == 409, f"queued download must be 409, got {exc.status_code}")
        else:
            _check(False, "queued export download must fail")

        # An expired export can no longer be downloaded.
        expired_payload = dict(payload)
        file_key_before = expired_payload.get("file_key")
        expired_payload["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).isoformat()
        stored = await db.get(TaskRun, task.id)
        assert stored is not None
        stored.payload = expired_payload
        await db.commit()
        try:
            await download_export(db, user, str(task.id))
        except ApiError as exc:
            _check(exc.status_code == 410, f"expired download must be 410, got {exc.status_code}")
        else:
            _check(False, "expired export download must fail")
        expired_status = await get_export_status(db, user, str(task.id))
        _check(expired_status["download_url"] is None, "expired export must hide download_url")

        # Opportunistic purge (triggered by expired download) removes the object and clears key.
        refreshed = await db.get(TaskRun, task.id)
        assert refreshed is not None
        payload_after = dict(refreshed.payload or {})
        _check(payload_after.get("file_key") is None, "expired purge must clear file_key")
        _check(payload_after.get("purged_at"), "expired purge must stamp purged_at")
        _check(isinstance(file_key_before, str) and bool(file_key_before), "test needs file_key")
        from app.integrations.storage import get_storage

        try:
            await get_storage().get(str(file_key_before))
        except Exception:
            pass
        else:
            _check(False, "expired export object must be deleted from storage")

        # Retention sweep is idempotent and reports already-purged rows as clean.
        sweep = await purge_expired_exports(db)
        _check(sweep["purged"] == 0, f"second sweep should be idempotent, got {sweep}")

    print("memory export check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
