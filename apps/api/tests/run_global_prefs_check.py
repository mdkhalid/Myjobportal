import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Job,
    RemoteType,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.admin.service import get_global_preferences
from app.modules.memory.global_preferences import get_global_weights
from app.modules.memory.preferences import record_preference_signal, set_learning_enabled


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        users = []
        for index in range(6):
            user = User(
                email=f"globalpref-{index}-{suffix}@example.com",
                password_hash=hash_password("correct-horse-battery"),
                full_name=f"Global Tester {index}",
                role=UserRole.user,
                status=UserStatus.active,
            )
            users.append(user)
        admin = User(
            email=f"globalpref-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Global Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        db.add_all([*users, admin])
        await db.flush()

        # 5 consented users save a remote job; 1 user denies learning.
        job = Job(
            title="Remote Backend Engineer",
            description="Python APIs, fully remote.",
            apply_url=f"https://example.com/apply/{suffix}-global",
            canonical_url=f"https://example.com/apply/{suffix}-global",
            content_hash=f"globalpref-{suffix}",
            remote_type=RemoteType.remote,
            skills=["python"],
        )
        db.add(job)
        await db.commit()

        for user in users[:5]:
            await set_learning_enabled(db, user, True)
            await record_preference_signal(db, user, job, "saved")
            await db.commit()

        denied = users[5]
        await set_learning_enabled(db, denied, False)
        await record_preference_signal(db, denied, job, "saved")
        await db.commit()

        weights = await get_global_weights(db)
        _check(
            weights.get("remote_type", {}).get("remote") is not None,
            f"remote aggregate must exist at threshold, got {weights}",
        )
        _check(weights["remote_type"]["remote"] > 0, "saved signals must be positive")

        # A key with <5 users must not appear: seniority only from 1 user.
        from app.db.models import Seniority

        job2 = Job(
            title="Principal Engineer",
            description="Leadership role.",
            apply_url=f"https://example.com/apply/{suffix}-global2",
            canonical_url=f"https://example.com/apply/{suffix}-global2",
            content_hash=f"globalpref2-{suffix}",
            seniority=Seniority.principal,
            skills=["python"],
        )
        db.add(job2)
        await db.commit()
        await record_preference_signal(db, users[0], job2, "saved")
        await db.commit()
        weights = await get_global_weights(db)
        _check(
            "principal" not in weights.get("seniority", {}),
            "below-threshold keys must never surface",
        )

        # Admin endpoint: admin sees thresholded rows; regular user denied.
        admin_view = await get_global_preferences(db, admin)
        _check(admin_view.enabled is True, "global prefs must be enabled")
        _check(
            any(item.key == "remote" for item in admin_view.items),
            "admin must see the remote aggregate",
        )
        try:
            await get_global_preferences(db, users[0])
        except ApiError as exc:
            _check(exc.status_code == 403, f"expected 403, got {exc.status_code}")
        else:
            _check(False, "non-admin must be denied")

    print("global prefs check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
