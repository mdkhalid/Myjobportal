import asyncio
import sys
import uuid

from sqlalchemy import func, select, text

from app.core.security import hash_password
from app.db.models import Notification, User, UserRole, UserStatus
from app.db.session import async_session_factory, set_user_context


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def _user(suffix: str, label: str) -> User:
    return User(
        email=f"rls-{label}-{suffix}@example.com",
        password_hash=hash_password("correct-horse-battery"),
        full_name=f"RLS {label}",
        role=UserRole.user,
        status=UserStatus.active,
    )


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        alice = await _user(suffix, "alice")
        bob = await _user(suffix, "bob")
        db.add_all([alice, bob])
        await db.flush()
        db.add_all(
            [
                Notification(user_id=alice.id, type="t", title="alice-1"),
                Notification(user_id=alice.id, type="t", title="alice-2"),
                Notification(user_id=bob.id, type="t", title="bob-1"),
            ]
        )
        await db.commit()
        alice_id, bob_id = str(alice.id), str(bob.id)

        # Owner connection bypasses RLS (documented pre-FORCE state): the
        # current_setting is not enforcement until the app role is used.
        owner_count = await db.scalar(select(func.count(Notification.id)))
        _check(owner_count is not None and owner_count >= 3, "owner sees all rows")

        try:
            # Act as the non-owner app role: policies now apply.
            await db.execute(text("SET ROLE myjobportal_app"))

            await set_user_context(db, alice_id)
            mine = list(
                (await db.scalars(select(Notification.title).order_by(Notification.title))).all()
            )
            _check(mine == ["alice-1", "alice-2"], f"alice sees only hers, got {mine}")

            # Explicit cross-user filter cannot leak other tenants' rows.
            leaked = await db.scalar(
                select(func.count(Notification.id)).where(Notification.user_id == bob_id)
            )
            _check(leaked == 0, f"RLS must hide bob rows from alice, got {leaked}")

            # WITH CHECK: inserting a row for another user is denied.
            try:
                db.add(Notification(user_id=bob_id, type="t", title="forged"))
                await db.flush()
            except Exception as exc:
                _check(
                    "row-level security" in str(exc).lower(),
                    f"expected RLS violation, got {type(exc).__name__}: {exc}",
                )
                await db.rollback()
            else:
                _check(False, "RLS must deny cross-user insert")

            # Context survives commit (ScopedAsyncSession reapplies SET LOCAL).
            # The rollback above may have returned the connection to the pool,
            # dropping the test-only SET ROLE; production connects as the app
            # role directly, so re-apply it here.
            await db.execute(text("SET ROLE myjobportal_app"))
            await set_user_context(db, alice_id)
            row = await db.scalar(select(Notification).where(Notification.title == "alice-1"))
            _check(row is not None, "alice row readable before commit")
            row.title = "alice-1-updated"
            await db.commit()
            still = await db.scalar(
                select(func.count(Notification.id)).where(Notification.user_id == bob_id)
            )
            _check(still == 0, "app.user_id context must survive commit")
            mine_after = list(
                (await db.scalars(select(Notification.title).order_by(Notification.title))).all()
            )
            _check(
                mine_after == ["alice-1-updated", "alice-2"],
                f"own rows still visible after commit, got {mine_after}",
            )

            # Switching tenant context switches visibility.
            await set_user_context(db, bob_id)
            bobs = list((await db.scalars(select(Notification.title))).all())
            _check(bobs == ["bob-1"], f"bob sees only his after switch, got {bobs}")
        finally:
            await db.rollback()
            await db.execute(text("RESET ROLE"))
            await db.commit()

    print("rls check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
