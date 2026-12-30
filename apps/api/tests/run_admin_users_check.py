import asyncio
import sys
import uuid

from sqlalchemy import select

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import AuditLog, User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.admin.service import patch_user, search_users


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        admin = User(
            email=f"admusers-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Admin Tester",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        target = User(
            email=f"lookupme-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Lookup Target",
            role=UserRole.user,
            status=UserStatus.pending,
        )
        other = User(
            email=f"someoneelse-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Regular Person",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([admin, target, other])
        await db.commit()

        # Non-admins are rejected everywhere.
        for action in ("search", "patch"):
            try:
                if action == "search":
                    await search_users(db, other, query=suffix)
                else:
                    await patch_user(db, other, str(target.id), status="active")
            except ApiError as exc:
                _check(exc.status_code == 403, f"{action}: expected 403, got {exc.status_code}")
            else:
                _check(False, f"{action}: non-admin must be rejected")

        # Search by email fragment finds exactly the target.
        found = await search_users(db, admin, query=f"lookupme-{suffix}")
        _check(len(found) == 1 and found[0].id == str(target.id), f"search mismatch: {found}")
        _check(found[0].status == "pending", "target starts pending")
        _check(found[0].email_verified is False, "target starts unverified")

        # Status filter + invalid status.
        actives = await search_users(db, admin, status="active")
        _check(all(item.status == "active" for item in actives), "status filter broken")
        try:
            await search_users(db, admin, status="bogus")
        except ApiError as exc:
            _check(exc.status_code == 422, f"expected 422, got {exc.status_code}")
        else:
            _check(False, "invalid status must 422")

        # Force-verify + activate; audited.
        updated = await patch_user(
            db, admin, str(target.id), status="active", email_verified=True
        )
        _check(updated.status == "active", "patch must activate")
        _check(updated.email_verified is True, "patch must force-verify")

        # Deleted is not a patchable state (no hard-delete path here).
        try:
            await patch_user(db, admin, str(target.id), status="deleted")
        except ApiError as exc:
            _check(exc.status_code == 422, f"expected 422 for deleted, got {exc.status_code}")
        else:
            _check(False, "deleted must not be patchable")

        audits = list(
            (
                await db.scalars(
                    select(AuditLog)
                    .where(AuditLog.action.in_(["user.searched", "user.updated"]))
                    .order_by(AuditLog.id.desc())
                )
            ).all()
        )
        _check(
            any(row.action == "user.updated" and row.entity_id == str(target.id) for row in audits),
            "patch must be audited",
        )
        _check(
            any(row.action == "user.searched" for row in audits),
            "search must be audited",
        )

    print("admin users check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
