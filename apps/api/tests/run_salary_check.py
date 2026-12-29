import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone

from app.core.security import hash_password
from app.db.models import Job, User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.career.salary import get_salary_insights


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"salary-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Salary Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        now = datetime.now(timezone.utc)
        jobs = []
        for index, (low, high) in enumerate([(100, 120), (200, 220), (300, None)]):
            job = Job(
                title=f"Backend Engineer {suffix}",
                description="Python APIs role.",
                apply_url=f"https://example.com/apply/{suffix}-sal-{index}",
                canonical_url=f"https://example.com/apply/{suffix}-sal-{index}",
                content_hash=f"salary-{suffix}-{index}",
                salary_min=low,
                salary_max=high,
                salary_currency="USD",
                posted_at=now - timedelta(days=1),
            )
            jobs.append(job)
        stale = Job(
            title=f"Backend Engineer {suffix} stale",
            description="Old posting.",
            apply_url=f"https://example.com/apply/{suffix}-sal-old",
            canonical_url=f"https://example.com/apply/{suffix}-sal-old",
            content_hash=f"salary-{suffix}-old",
            salary_min=9999,
            salary_max=9999,
            salary_currency="USD",
            posted_at=now - timedelta(days=400),
        )
        db.add_all([*jobs, stale])
        await db.commit()

        out = await get_salary_insights(
            db, currency="USD", title_contains=suffix, window_days=180
        )
        _check(out.sample_size == 3, f"expected n=3 within window, got {out.sample_size}")
        _check(out.band.min == 110.0, f"min midpoint wrong: {out.band.min}")
        _check(out.band.max == 300.0, f"max midpoint wrong: {out.band.max}")
        _check(out.warnings, "small sample must warn")

    print("salary check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
